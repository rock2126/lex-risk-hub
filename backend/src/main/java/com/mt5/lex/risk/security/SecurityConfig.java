package com.mt5.lex.risk.security;

import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.crypto.factory.PasswordEncoderFactories;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.SecurityContextHolderFilter;

@Configuration
public class SecurityConfig {
  @Bean
  PasswordEncoder passwords() {
    return PasswordEncoderFactories.createDelegatingPasswordEncoder();
  }

  @Bean
  SecurityFilterChain apiSecurity(HttpSecurity http, ConsoleUsers users) throws Exception {
    return http.addFilterAfter(new SessionRevisionFilter(users), SecurityContextHolderFilter.class)
        .authorizeHttpRequests(
            auth ->
                auth.requestMatchers(HttpMethod.GET, "/api/health/ready")
                    .permitAll()
                    .requestMatchers("/api/session/csrf", "/api/session/login", "/error")
                    .permitAll()
                    .requestMatchers("/api/users/*/company-access")
                    .hasRole("ADMIN")
                    .requestMatchers(HttpMethod.GET, "/api/users", "/api/users/**")
                    .hasAuthority("USER_READ")
                    .requestMatchers("/api/users", "/api/users/**")
                    .hasAuthority("USER_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/roles", "/api/roles/**")
                    .hasAnyAuthority("ROLE_READ", "USER_READ")
                    .requestMatchers("/api/roles", "/api/roles/**")
                    .hasAuthority("ROLE_WRITE")
                    .requestMatchers(
                        HttpMethod.GET,
                        "/api/admin/policy",
                        "/api/admin/channels",
                        "/api/admin/channels/**",
                        "/api/admin/mail-services")
                    .hasAuthority("POLICY_READ")
                    .requestMatchers(
                        "/api/admin/policy",
                        "/api/admin/channels",
                        "/api/admin/channels/**")
                    .hasAuthority("POLICY_WRITE")
                    .requestMatchers(
                        HttpMethod.GET,
                        "/api/admin/sources/mt5-quotes/**",
                        "/api/admin/sources/manager-api/**",
                        "/api/admin/sources/mt5-snapshot/**")
                    .hasAuthority("SOURCE_WRITE")
                    .requestMatchers(HttpMethod.PUT, "/api/admin/sources/**")
                    .hasAuthority("SOURCE_WRITE")
                    .requestMatchers("/api/admin/**")
                    .hasRole("ADMIN")
                    .requestMatchers(
                        HttpMethod.GET,
                        "/api/session",
                        "/api/session/profile",
                        "/api/session/policy",
                        "/api/rules/schemas",
                        "/api/sources/options",
                        "/api/sources/connections")
                    .authenticated()
                    .requestMatchers(
                        HttpMethod.PUT, "/api/session/password", "/api/session/profile")
                    .authenticated()
                    .requestMatchers(HttpMethod.GET, "/api/routing-rules", "/api/routing-rules/**")
                    .hasAuthority("REPORT_READ")
                    .requestMatchers("/api/routing-rules", "/api/routing-rules/**")
                    .hasAuthority("ROUTING_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/exposure-limits")
                    .hasAuthority("REPORT_READ")
                    .requestMatchers(HttpMethod.PUT, "/api/exposure-limits/*")
                    .hasAuthority("LIMIT_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/liquidity")
                    .hasAuthority("REPORT_READ")
                    .requestMatchers("/api/liquidity", "/api/liquidity/**")
                    .hasAuthority("LP_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/dashboard")
                    .hasAuthority("DASHBOARD_READ")
                    .requestMatchers(
                        HttpMethod.GET, "/api/reports/**", "/api/analysis/**", "/api/mt5/**")
                    .hasAuthority("REPORT_READ")
                    .requestMatchers(HttpMethod.GET, "/api/alerts", "/api/alerts/**")
                    .hasAuthority("ALERT_READ")
                    .requestMatchers("/api/alerts/**")
                    .hasAuthority("ALERT_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/rules/scope-options")
                    .hasAuthority("RULE_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/rules", "/api/rules/**")
                    .hasAuthority("RULE_READ")
                    .requestMatchers("/api/rules", "/api/rules/**")
                    .hasAuthority("RULE_WRITE")
                    // Raw collector payloads include account and trading data, beyond the
                    // connection health and counters shown by the Sources menu.
                    .requestMatchers(HttpMethod.GET, "/api/sources/*/snapshot")
                    .hasRole("ADMIN")
                    .requestMatchers(HttpMethod.GET, "/api/sources", "/api/sources/**")
                    .hasAuthority("SOURCE_READ")
                    .requestMatchers(HttpMethod.GET, "/api/settings/**")
                    .hasAuthority("SETTING_READ")
                    .requestMatchers("/api/settings/**")
                    .hasAuthority("SETTING_WRITE")
                    .requestMatchers(HttpMethod.GET, "/api/audit")
                    .hasAuthority("AUDIT_READ")
                    .requestMatchers("/api/sources/*/events")
                    .hasRole("ADMIN")
                    .anyRequest()
                    .denyAll())
        .exceptionHandling(
            errors -> errors.authenticationEntryPoint((req, res, e) -> res.setStatus(401)))
        .formLogin(
            form ->
                form.loginProcessingUrl("/api/session/login")
                    .successHandler((req, res, auth) -> res.setStatus(HttpServletResponse.SC_OK))
                    .failureHandler(
                        (req, res, e) -> res.setStatus(HttpServletResponse.SC_UNAUTHORIZED)))
        .logout(
            logout ->
                logout
                    .logoutUrl("/api/session/logout")
                    .logoutSuccessHandler(
                        (req, res, auth) -> res.setStatus(HttpServletResponse.SC_OK)))
        .requestCache(cache -> cache.disable())
        .build();
  }
}
