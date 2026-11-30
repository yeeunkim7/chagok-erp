package com.smallbiz.reconciliation.receivables;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import java.sql.SQLException;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.jdbc.BadSqlGrammarException;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class ReceivablesStorageErrorsTest {
    private final Logger logger = (Logger) LoggerFactory.getLogger(ReceivablesStorageErrors.class);
    private final ListAppender<ILoggingEvent> output = new ListAppender<>();

    @BeforeEach void capture() {
        output.start();
        logger.addAppender(output);
    }

    @AfterEach void detach() {
        logger.detachAppender(output);
        output.stop();
    }

    @Test void controllerLogsSafeFieldsAndKeepsExisting503() throws Exception {
        var service = mock(ReceivablesService.class);
        var tenant = UUID.randomUUID();
        var payment = UUID.randomUUID();
        String sql = "SELECT sensitive_column FROM synthetic_bank";
        var mvc = MockMvcBuilders.standaloneSetup(new ReceivablesController(service, mock(InvoiceCancellationService.class))).build();
        for (String state : List.of("42601", "42P01")) {
            var exception = new BadSqlGrammarException("Synthetic customer 19374523", sql,
                    new SQLException("Synthetic customer 19374523", state));
            exception.setStackTrace(new StackTraceElement[] {
                    new StackTraceElement("org.springframework.jdbc.JdbcTemplate", "query", null, 1),
                    new StackTraceElement("com.smallbiz.reconciliation.receivables.ReceivablesService", "payment", null, 180),
                    new StackTraceElement("com.smallbiz.reconciliation.receivables.ReceivablesController", "payment", null, 72)
            });
            doAnswer(call -> { throw exception; }).when(service).getPayment(tenant, payment);

            mvc.perform(get("/api/v1/tenants/{tenant}/payments/{id}", tenant, payment)
                            .queryParam("name", "Synthetic customer").header("Authorization", "Bearer synthetic-token"))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(header().doesNotExist("Retry-After"))
                    .andExpect(jsonPath("$.code").value("RECEIVABLE_STORAGE_UNAVAILABLE"))
                    .andExpect(jsonPath("$.message").value("Receivables storage is unavailable."));

            var event = onlyEvent(Level.ERROR);
            assertThat(event.getFormattedMessage())
                    .contains("category=sql_error", "exception=BadSqlGrammarException", "sqlState=" + state, "method=GET",
                            "route=/api/v1/tenants/{tenantId}/payments/{id}",
                            "location=com.smallbiz.reconciliation.receivables.ReceivablesService.payment:180")
                    .doesNotContain("Synthetic customer", "19374523", sql, tenant.toString(), payment.toString(),
                            "synthetic-token", "JdbcTemplate.query", "ReceivablesController.payment");
            output.list.clear();
        }
    }

    @ParameterizedTest
    @CsvSource({"40P01,deadlock", "08006,connection", "55P03,lock_unavailable"})
    void mapsStatesWithoutChangingReadResponses(String state, String category) {
        var response = ReceivablesStorageErrors.databaseFailure(
                new DataAccessResourceFailureException("private detail", new SQLException("private detail", state)),
                new MockHttpServletRequest("GET", "/private/path"), "STORAGE", "Storage unavailable.");
        assertThat(response.getStatusCode().value()).isEqualTo(503);
        assertThat(response.getBody()).containsEntry("code", "STORAGE");
        assertThat(response.getHeaders().containsHeader("Retry-After")).isFalse();
        assertThat(onlyEvent(Level.WARN).getFormattedMessage())
                .contains("category=" + category, "sqlState=" + state, "route=unknown")
                .doesNotContain("/private/path", "private detail");
    }

    @Test void ledgerIntegrityUsesErrorLevelWithoutLoggingMessage() {
        ReceivablesStorageErrors.ledgerIntegrityFailure(new IllegalStateException("private detail"),
                new MockHttpServletRequest("GET", "/private/path"));
        assertThat(onlyEvent(Level.ERROR).getFormattedMessage())
                .contains("category=ledger_integrity", "sqlState=unknown")
                .doesNotContain("private detail", "/private/path");
    }

    private ILoggingEvent onlyEvent(Level level) {
        assertThat(output.list).hasSize(1);
        var event = output.list.getFirst();
        assertThat(event.getLevel()).isEqualTo(level);
        assertThat(event.getThrowableProxy()).isNull();
        return event;
    }
}
