-- message_log: one row per WhatsApp template message we send (or try to send) to a person.
-- Today only the abandoned-checkout reminder writes here (template 'checkout_reminder'); the other
-- templates (report delivered, lead welcome, payment failed) plug in later with their own `template`.
-- dedupe_key is a short text label that is the "never send twice" lock: the database refuses a second
-- row with the same label, so two runs can never both send the same message. winback.py builds it as
-- '<template>:<phone10>' (once per person). For per-report templates use '<template>:<report_id>'.
-- phone10 = the last 10 digits of the number messaged, written when the row is created.
-- OWNER APPLIES THIS BY HAND (no migration runner). `template` is text, not a fixed list, so a new
-- template needs NO change here.
CREATE TABLE message_log (
    dedupe_key VARCHAR(120) NOT NULL,
    template   VARCHAR(40)  NOT NULL,
    phone10    VARCHAR(10)  NOT NULL,
    report_id  VARCHAR(32)  NULL,
    status     ENUM('claimed','sent','skipped','failed') NOT NULL DEFAULT 'claimed',
    note       VARCHAR(200) NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (dedupe_key),
    KEY idx_msglog_template_phone (template, phone10),
    KEY idx_msglog_report (report_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- OPTIONAL, only if payments grows into the hundreds of thousands (the finder scans payments by
-- time window today; 26k rows ran in ~8 ms). Owner runs it if the "[winback]" run time ever grows:
--   CREATE INDEX idx_pay_status_created ON payments (status, created_at);
