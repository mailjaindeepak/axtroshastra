-- message_log: one row per WhatsApp template message we send (or try to send) to a person.
-- Written by winback.py: template 'checkout_reminder' (abandoned checkout) and 'lead_reminder' (abandoned lead).
-- dedupe_key is a short text label that is the "never send twice" lock: the database refuses a second
-- row with the same label, so two runs can never both send the same message. winback.py builds it as
-- '<template>:<phone10>' (once per person).
-- phone10 = the last 10 digits of the number messaged, written when the row is created.
-- attempts = how many times a send was tried (a clear rejection is retried, see winback.MAX_ATTEMPTS).
-- winback.ensure_table() runs this file before the first use, so nobody has to apply it by hand.
CREATE TABLE IF NOT EXISTS message_log (
    dedupe_key VARCHAR(120) NOT NULL,
    template   VARCHAR(40)  NOT NULL,
    phone10    VARCHAR(10)  NOT NULL,
    report_id  VARCHAR(32)  NULL,
    status     ENUM('claimed','sent','skipped','failed') NOT NULL DEFAULT 'claimed',
    attempts   INT          NOT NULL DEFAULT 1,
    note       VARCHAR(200) NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (dedupe_key),
    KEY idx_msglog_template_phone (template, phone10),
    KEY idx_msglog_report (report_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- OPTIONAL, only if payments grows into the hundreds of thousands:
--   CREATE INDEX idx_pay_status_created ON payments (status, created_at);
