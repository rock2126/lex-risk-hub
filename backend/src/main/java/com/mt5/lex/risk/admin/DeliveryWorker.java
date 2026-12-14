package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.admin.AlertDeliveryTransport.Delivery;
import com.mt5.lex.risk.admin.AlertDeliveryTransport.Destination;
import java.util.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class DeliveryWorker {
  private static final Logger log = LoggerFactory.getLogger(DeliveryWorker.class);
  private final JdbcTemplate jdbc;
  private final TransactionTemplate tx;
  private final AlertDeliveryTransport transport;
  private final SecretCipher secrets;

  private record Job(Delivery alert, String lease, int attempts) {}

  public DeliveryWorker(
      JdbcTemplate jdbc,
      TransactionTemplate tx,
      AlertDeliveryTransport transport,
      SecretCipher secrets) {
    this.jdbc = jdbc;
    this.tx = tx;
    this.transport = transport;
    this.secrets = secrets;
  }

  @Scheduled(
      fixedDelayString = "${lex.notifications.poll-ms:5000}",
      scheduler = "deliveryScheduler")
  public void deliver() {
    jdbc.update(
        """
UPDATE alert_delivery d LEFT JOIN retained_risk_alert a ON a.id=d.alert_id
SET d.state='cancelled',d.lease=NULL
WHERE d.state IN ('pending','sending') AND d.next_attempt<=CURRENT_TIMESTAMP(6) AND a.id IS NULL
""");
    for (int i = 0; i < 25; i++) {
      Job job = tx.execute(status -> claim());
      if (job == null) return;
      var alert = job.alert;
      String state;
      try {
        var targets =
            jdbc.query(
                """
SELECT smtp_id,sender,sender_name,recipient,destination,credential FROM alert_channel
WHERE data_mode=? AND channel=? AND enabled=TRUE AND revision=?
""",
                (r, n) -> {
                  String purpose = alert.mode() + "/" + alert.channel();
                  return new Destination(
                      r.getObject(1, Long.class),
                      r.getString(2),
                      r.getString(3),
                      r.getString(4),
                      secrets.decrypt(r.getString(5), purpose + "/url"),
                      secrets.decrypt(r.getString(6), purpose + "/token"));
                },
                alert.mode(),
                alert.channel(),
                alert.revision());
        if (targets.isEmpty()) state = "cancelled";
        else {
          transport.send(alert, targets.get(0));
          state = "sent";
        }
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
        return;
      } catch (Exception failure) {
        log.warn(
            "Alert delivery failed (mode={}, alertId={}, channel={}, attempt={}, type={}, location={})",
            alert.mode(),
            alert.id(),
            alert.channel(),
            job.attempts,
            failure.getClass().getSimpleName(),
            failure.getStackTrace().length == 0 ? "unknown" : failure.getStackTrace()[0]);
        state = job.attempts >= 5 ? "failed" : "pending";
      }
      int delay = 15 << (Math.min(5, job.attempts) - 1);
      jdbc.update(
          "UPDATE alert_delivery SET"
              + " state=?,next_attempt=TIMESTAMPADD(SECOND,?,CURRENT_TIMESTAMP(6)),lease=NULL WHERE"
              + " alert_id=? AND channel=? AND lease=?",
          state,
          delay,
          alert.id(),
          alert.channel(),
          job.lease);
    }
  }

  private Job claim() {
    var rows =
        jdbc.query(
            """
SELECT d.alert_id,d.channel,d.data_mode,d.config_revision,a.summary,a.priority,a.occurred_at,d.attempts
FROM alert_delivery d JOIN retained_risk_alert a ON a.id=d.alert_id
WHERE d.state IN ('pending','sending') AND d.next_attempt<=CURRENT_TIMESTAMP(6)
ORDER BY d.next_attempt,d.alert_id,d.channel LIMIT 1 FOR UPDATE SKIP LOCKED
""",
            (r, n) ->
                new Job(
                    new Delivery(
                        r.getLong(1),
                        r.getString(2),
                        r.getString(3),
                        r.getLong(4),
                        r.getString(5),
                        r.getString(6),
                        r.getTimestamp(7).toInstant().toString()),
                    UUID.randomUUID().toString(),
                    r.getInt(8) + 1));
    if (rows.isEmpty()) return null;
    var job = rows.get(0);
    jdbc.update(
        "UPDATE alert_delivery SET"
            + " state='sending',attempts=?,lease=?,next_attempt=TIMESTAMPADD(MINUTE,2,CURRENT_TIMESTAMP(6))"
            + " WHERE alert_id=? AND channel=?",
        job.attempts,
        job.lease,
        job.alert.id(),
        job.alert.channel());
    return job;
  }
}
