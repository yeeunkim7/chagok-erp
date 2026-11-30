package com.smallbiz.reconciliation.receivables;

import jakarta.servlet.http.HttpServletRequest;
import java.sql.SQLException;
import java.util.Map;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.web.servlet.HandlerMapping;
import org.springframework.web.util.pattern.PathPattern;

public final class ReceivablesStorageErrors {
    private static final Logger LOG = LoggerFactory.getLogger(ReceivablesStorageErrors.class);
    private static final Pattern SQL_STATE = Pattern.compile("[0-9A-Z]{5}");
    private static final String UNKNOWN = "unknown";

    private ReceivablesStorageErrors() {}

    public static ResponseEntity<Map<String, String>> databaseFailure(DataAccessException error, HttpServletRequest request,
            String fallbackCode, String fallbackMessage) {
        String state = sqlState(error);
        // The current POST routes in these controllers use the scoped lock timeout and no NOWAIT queries.
        boolean timedOut = "55P03".equals(state) && "POST".equals(request.getMethod());
        log(error, request, timedOut ? "lock_timeout" : databaseCategory(state), state);
        if (timedOut) {
            return ResponseEntity.status(503).header(HttpHeaders.RETRY_AFTER, "1")
                    .body(Map.of("code", "RECEIVABLE_LOCK_TIMEOUT", "message", "The record is busy. Retry with the same idempotency key."));
        }
        return ResponseEntity.status(503).body(Map.of("code", fallbackCode, "message", fallbackMessage));
    }

    public static void ledgerIntegrityFailure(RuntimeException error, HttpServletRequest request) {
        log(error, request, "ledger_integrity", UNKNOWN);
    }

    private static String sqlState(Throwable cause) {
        for (int depth = 0; cause != null && depth < 16; depth++) {
            if (cause instanceof SQLException sql) {
                String state = sql.getSQLState();
                if (state != null && SQL_STATE.matcher(state).matches()) return state;
                if (cause.getCause() == null) {
                    cause = sql.getNextException();
                    continue;
                }
            }
            cause = cause.getCause();
        }
        return UNKNOWN;
    }

    private static String databaseCategory(String state) {
        if ("55P03".equals(state)) return "lock_unavailable";
        if ("40P01".equals(state)) return "deadlock";
        if (state.startsWith("08")) return "connection";
        if (state.startsWith("42")) return "sql_error";
        return "storage";
    }

    private static void log(RuntimeException error, HttpServletRequest request, String category, String state) {
        String method = switch (request.getMethod()) {
            case "GET" -> "GET";
            case "HEAD" -> "HEAD";
            case "POST" -> "POST";
            default -> UNKNOWN;
        };
        Object pattern = request.getAttribute(HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE);
        String route = switch (pattern) {
            case String text -> text;
            case PathPattern path -> path.getPatternString();
            case null, default -> UNKNOWN;
        };
        String location = UNKNOWN;
        for (StackTraceElement frame : error.getStackTrace()) {
            if (frame.getClassName().startsWith("com.smallbiz.")) {
                location = frame.getClassName() + "." + frame.getMethodName() + ":" + frame.getLineNumber();
                break;
            }
        }
        // Log safe fields only. Passing the exception itself would also print its SQL and parameters.
        boolean errorLevel = "ledger_integrity".equals(category) || "sql_error".equals(category);
        var event = errorLevel ? LOG.atError() : LOG.atWarn();
        event.log("receivables_failure category={} exception={} sqlState={} method={} route={} location={}",
                category, error.getClass().getSimpleName(), state, method, route, location);
    }
}
