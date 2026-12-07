package com.mt5.lex.risk;

import org.springframework.boot.availability.ApplicationAvailability;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ReadinessController {
  private final ApplicationAvailability availability;

  public ReadinessController(ApplicationAvailability availability) {
    this.availability = availability;
  }

  @GetMapping("/api/health/ready")
  public ResponseEntity<Void> ready() {
    var status =
        availability.getReadinessState() == ReadinessState.ACCEPTING_TRAFFIC
            ? HttpStatus.OK
            : HttpStatus.SERVICE_UNAVAILABLE;
    return ResponseEntity.status(status).build();
  }
}
