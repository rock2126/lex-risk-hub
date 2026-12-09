package com.mt5.lex.risk;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.util.TreeSet;
import org.junit.jupiter.api.Test;
import org.springframework.context.annotation.ClassPathScanningCandidateComponentProvider;
import org.springframework.core.type.filter.AnnotationTypeFilter;
import org.springframework.util.ReflectionUtils;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.context.support.StaticWebApplicationContext;
import org.springframework.web.servlet.mvc.method.RequestMappingInfo;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;

/** Discover Spring's method/path pairs, including inherited handlers and mapping aliases. */
class ApiRoutesTest {
  static class MappingReader extends RequestMappingHandlerMapping {
    RequestMappingInfo read(Method method, Class<?> controller) {
      return getMappingForMethod(method, controller);
    }
  }

  @Test
  void exportPublicApiRoutes() throws Exception {
    var routes = new TreeSet<String>();
    var scanner = new ClassPathScanningCandidateComponentProvider(false);
    scanner.addIncludeFilter(new AnnotationTypeFilter(RestController.class));
    try (var context = new StaticWebApplicationContext()) {
      context.refresh();
      var mappings = new MappingReader();
      mappings.setApplicationContext(context);
      mappings.afterPropertiesSet();
      for (var bean : scanner.findCandidateComponents("com.mt5.lex.risk")) {
        var controller = Class.forName(bean.getBeanClassName());
        for (var method : ReflectionUtils.getUniqueDeclaredMethods(controller)) {
          var mapping = mappings.read(method, controller);
          if (mapping == null) continue;
          for (var verb : mapping.getMethodsCondition().getMethods())
            for (var path : mapping.getPatternValues()) routes.add(verb.name() + " " + path);
        }
      }
    }
    // Spring Security handles these two requests before MVC dispatch.
    routes.add("POST /api/session/login");
    routes.add("POST /api/session/logout");
    assertTrue(routes.contains("GET /api/mt5/{kind}/csv"));
    assertTrue(routes.contains("GET /api/admin/sources/mt5-quotes/{source}"));
    assertTrue(routes.contains("PUT /api/admin/sources/mt5-quotes/{source}"));
    assertTrue(routes.contains("GET /api/admin/sources/manager-api/{source}"));
    assertTrue(routes.contains("PUT /api/admin/sources/manager-api/{source}"));
    assertTrue(routes.contains("GET /api/admin/sources/mt5-snapshot/{source}"));
    assertTrue(routes.contains("PUT /api/admin/sources/mt5-snapshot/{source}"));
    assertTrue(routes.stream().noneMatch(route -> route.contains("/api/vts/")));
    new ObjectMapper()
        .writerWithDefaultPrettyPrinter()
        .writeValue(Path.of("target/api-routes.json").toFile(), routes);
  }
}
