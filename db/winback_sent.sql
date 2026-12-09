-- winback_sent: one row per report we have tried to send the abandoned-checkout
-- WhatsApp reminder for. The PRIMARY KEY is the dedupe lock: winback.claim()
-- inserts first, so two runs can never both message the same report.
-- phone10 = the last 10 digits of the number we messaged, written AT CLAIM TIME, so one person
-- is reminded once even if they have several reports or a report later changes owner.
-- OWNER APPLIES THIS BY HAND (no migration runner). Written only by winback.py.
CREATE TABLE winback_sent (
    report_id VARCHAR(32)  NOT NULL,
    phone10   VARCHAR(10)  NOT NULL,
    sent_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status    ENUM('claimed','sent','skipped','failed') NOT NULL DEFAULT 'claimed',
    note      VARCHAR(200) NULL,
    PRIMARY KEY (report_id),
    KEY idx_winback_phone (phone10)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- OPTIONAL, only if payments grows into the hundreds of thousands (the finder scans payments by
-- time window today; 26k rows ran in ~8 ms). Owner runs it if the "[winback]" run time ever grows:
--   CREATE INDEX idx_pay_status_created ON payments (status, created_at);
