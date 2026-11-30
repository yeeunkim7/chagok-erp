package com.smallbiz.reconciliation.receivables;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public final class ReceivablesLockTimeout {
    private final JdbcTemplate jdbc;
    private final String timeout;

    ReceivablesLockTimeout(JdbcTemplate jdbc, @Value("${app.receivables.lock-timeout-ms:2000}") int milliseconds) {
        if (milliseconds < 50 || milliseconds > 10000) {
            throw new IllegalArgumentException("app.receivables.lock-timeout-ms must be between 50 and 10000");
        }
        this.jdbc = jdbc;
        this.timeout = milliseconds + "ms";
    }

    /** Call on the transaction-bound connection before any statements that can wait for a lock. */
    public void apply() {
        jdbc.queryForObject("SELECT set_config('lock_timeout', ?, true)", String.class, timeout);
    }
}
