package com.mt5.lex.risk.admin;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

@Configuration
public class DeliveryScheduling {
  @Bean
  ThreadPoolTaskScheduler taskScheduler(
      @Value("${spring.task.scheduling.pool.size:4}") int poolSize) {
    return scheduler("risk-schedule-", poolSize);
  }

  @Bean
  ThreadPoolTaskScheduler deliveryScheduler() {
    return scheduler("risk-delivery-", 1);
  }

  @Bean
  ThreadPoolTaskScheduler managerSourceScheduler() {
    return scheduler("risk-manager-", 2);
  }

  private ThreadPoolTaskScheduler scheduler(String prefix, int size) {
    var scheduler = new ThreadPoolTaskScheduler();
    scheduler.setPoolSize(size);
    scheduler.setThreadNamePrefix(prefix);
    scheduler.setRemoveOnCancelPolicy(true);
    return scheduler;
  }
}
