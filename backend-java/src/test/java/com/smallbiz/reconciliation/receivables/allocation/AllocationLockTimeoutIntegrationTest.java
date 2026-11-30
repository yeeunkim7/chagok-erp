package com.smallbiz.reconciliation.receivables.allocation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.smallbiz.reconciliation.vendor.RejectDevelopmentDatabaseInitializer;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@SpringBootTest(properties = "app.receivables.lock-timeout-ms=200")
@AutoConfigureMockMvc
@ActiveProfiles("test")
@ContextConfiguration(initializers = RejectDevelopmentDatabaseInitializer.class)
class AllocationLockTimeoutIntegrationTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactions;

    private UUID tenant;
    private UUID account;
    private String bearer;

    @Test void paymentLockTimeoutRollsBackAndSameKeyCanRetry() throws Exception {
        createOwner();
        var counterparty = create("counterparties", Map.of("code", "LOCK", "name", "Synthetic customer"));
        var invoice = create("invoices", Map.of("counterpartyId", counterparty.path("id").asText(),
                "invoiceNumber", "LOCK-1", "amount", "100", "issueDate", "2026-01-01", "dueDate", "2026-01-31"));
        var payment = create("payments", Map.of("amount", "100", "bookedDate", "2026-01-01"));
        UUID paymentId = UUID.fromString(payment.path("id").asText());
        var body = Map.<String, Object>of("lines", List.of(Map.of("paymentId", paymentId.toString(),
                "invoiceId", invoice.path("id").asText(), "amount", "40")));

        try (var worker = Executors.newSingleThreadExecutor()) {
            new TransactionTemplate(transactions).executeWithoutResult(tx -> {
                jdbc.queryForObject("SELECT id FROM receivable_payment WHERE tenant_id=? AND id=? FOR UPDATE",
                        UUID.class, tenant, paymentId);
                var request = worker.submit(() -> send("allocations", "timeout-retry", body));
                try {
                    // The holder releases the row only after observing the response or failing the test.
                    var response = request.get(4, TimeUnit.SECONDS);
                    assertThat(response.getStatus()).isEqualTo(503);
                    assertThat(response.getHeader("Retry-After")).isEqualTo("1");
                    var error = mapper.readTree(response.getContentAsString());
                    assertThat(error.size()).isEqualTo(2);
                    assertThat(error.path("code").asText()).isEqualTo("RECEIVABLE_LOCK_TIMEOUT");
                    assertThat(error.path("message").asText()).isNotBlank();
                    for (String table : List.of("receivable_allocation_batch", "receivable_allocation_line",
                            "receivable_allocation_audit", "receivable_allocation_command")) {
                        assertThat(count(table)).as(table).isZero();
                    }
                } catch (Exception ex) {
                    throw new AssertionError("Allocation did not return its timeout response with the row still locked", ex);
                }
            });
        }
        assertThat(send("allocations", "timeout-retry", body).getStatus()).isEqualTo(201);
        assertThat(count("receivable_allocation_line")).isEqualTo(1);
        assertThat(count("receivable_allocation_command")).isEqualTo(1);
    }

    private void createOwner() throws Exception {
        var signup = mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON)
                .content(mapper.writeValueAsString(Map.of("login", "lock-test-" + UUID.randomUUID(),
                        "password", "synthetic-password", "tenantName", "Synthetic shop"))))
                .andExpect(status().isCreated()).andReturn().getResponse();
        bearer = "Bearer " + mapper.readTree(signup.getContentAsString()).path("accessToken").asText();
        var me = mapper.readTree(mvc.perform(get("/api/v1/auth/me").header("Authorization", bearer))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString());
        account = UUID.fromString(me.path("accountId").asText());
        tenant = UUID.fromString(me.path("tenants").get(0).path("id").asText());
    }

    private JsonNode create(String path, Map<String, Object> body) throws Exception {
        var response = send(path, "setup", body);
        assertThat(response.getStatus()).isEqualTo(201);
        return mapper.readTree(response.getContentAsString());
    }

    private MockHttpServletResponse send(String path, String key, Map<String, Object> body) throws Exception {
        return mvc.perform(post("/api/v1/tenants/{tenant}/" + path, tenant).header("Authorization", bearer)
                .header("Idempotency-Key", key).contentType(MediaType.APPLICATION_JSON)
                .content(mapper.writeValueAsString(body))).andReturn().getResponse();
    }

    private int count(String table) {
        return jdbc.queryForObject("SELECT count(*) FROM " + table + " WHERE tenant_id=?", Integer.class, tenant);
    }

    @AfterEach void cleanup() {
        if (tenant == null) return;
        for (String table : List.of("receivable_allocation_command", "receivable_allocation_audit",
                "receivable_allocation_line", "receivable_allocation_batch", "receivable_registration_request",
                "receivable_invoice", "receivable_payment", "receivable_counterparty", "app_membership")) {
            jdbc.update("DELETE FROM " + table + " WHERE tenant_id=?", tenant);
        }
        jdbc.update("DELETE FROM app_session WHERE account_id=?", account);
        jdbc.update("DELETE FROM app_tenant WHERE id=?", tenant);
        jdbc.update("DELETE FROM app_account WHERE id=?", account);
    }
}
