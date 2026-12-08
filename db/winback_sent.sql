-- winback_sent: one row per report we have tried to send the abandoned-checkout
-- WhatsApp reminder for. The PRIMARY KEY is the dedupe lock: winback.claim()
-- inserts first, so two runs can never both message the same report.
-- OWNER APPLIES THIS BY HAND (no migration runner). Written only by winback.py.
CREATE TABLE winback_sent (
    report_id VARCHAR(32)  NOT NULL,
    sent_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status    ENUM('claimed','sent','skipped','failed') NOT NULL DEFAULT 'claimed',
    note      VARCHAR(200) NULL,
    PRIMARY KEY (report_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
