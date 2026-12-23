#!/bin/bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_python() {
    if ! command -v python3 &> /dev/null; then
        print_error "Python3 not found!"
        exit 1
    fi
    
    if [ -z "$VIRTUAL_ENV" ]; then
        print_warning "Virtual environment not activated. Consider activating venv."
    fi
}

install_deps() {
    print_info "Installing test dependencies..."
    pip install -r requirements-test.txt -q
    print_success "Dependencies installed"
}

run_unit_tests() {
    print_info "Running unit tests..."
    uv run pytest unit/ \
        -v \
        -s \
        --tb=short \
        -m "unit or not integration and not e2e and not fuzz and not stress" \
        "$@"
    print_success "Unit tests completed"
}

run_integration_tests() {
    print_info "Running integration tests..."
    
    if ! nc -z localhost 6379 2>/dev/null; then
        print_warning "Redis is not available. Some tests will be skipped."
    fi
    
    RUN_INTEGRATION=1 REDIS_AVAILABLE=1 uv run pytest integration/ \
        -v \
        -s \
        --tb=short \
        -m "integration" \
        "$@"
    print_success "Integration tests completed"
}

run_fuzz_tests() {
    print_info "Running fuzz tests..."
    uv run pytest fuzz/ \
        -v \
        -s \
        --tb=short \
        -m "fuzz" \
        "$@"
    print_success "Fuzz tests completed"
}

run_e2e_tests() {
    print_info "Running E2E tests..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    
    print_info "Connecting to $MT5_HOST:$MT5_PORT"
    
    MT5_HOST="$MT5_HOST" MT5_PORT="$MT5_PORT" uv run pytest e2e/ \
        -v \
        -s \
        --tb=short \
        "$@"
    print_success "E2E tests completed"
}

run_stress_tests() {
    print_info "Running stress tests..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    
    print_info "Connecting to $MT5_HOST:$MT5_PORT"
    
    RUN_STRESS=1 MT5_HOST="$MT5_HOST" MT5_PORT="$MT5_PORT" uv run pytest stress/ \
        -v \
        -s \
        --tb=short \
        "$@"
    print_success "Stress tests completed"
}

run_locust() {
    print_info "Starting Locust load test (full)..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    USERS="${USERS:-50}"
    SPAWN_RATE="${SPAWN_RATE:-10}"
    RUN_TIME="${RUN_TIME:-3m}"
    
    if [ "$1" == "--headless" ] || [ "$1" == "-h" ]; then
        shift
        USERS="${1:-$USERS}"
        SPAWN_RATE="${2:-$SPAWN_RATE}"
        RUN_TIME="${3:-$RUN_TIME}"
        
        print_info "Running headless: $USERS users, spawn rate $SPAWN_RATE, runtime $RUN_TIME"
        
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/locustfile.py \
            --host="$MT5_HOST:$MT5_PORT" \
            --users "$USERS" \
            --spawn-rate "$SPAWN_RATE" \
            --run-time "$RUN_TIME" \
            --headless \
            --csv="tests/reports/locust_full_$(date +%Y%m%d_%H%M%S)"
    else
        print_info "Open http://localhost:8089 in your browser"
        print_info "Connecting to $MT5_HOST:$MT5_PORT"
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/locustfile.py --host="$MT5_HOST:$MT5_PORT"
    fi
}

run_locust_simple() {
    print_info "Starting Locust load test (simple)..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    USERS="${USERS:-50}"
    SPAWN_RATE="${SPAWN_RATE:-10}"
    RUN_TIME="${RUN_TIME:-3m}"
    
    if [ "$1" == "--headless" ] || [ "$1" == "-h" ]; then
        shift
        USERS="${1:-$USERS}"
        SPAWN_RATE="${2:-$SPAWN_RATE}"
        RUN_TIME="${3:-$RUN_TIME}"
        
        print_info "Running headless: $USERS users, spawn rate $SPAWN_RATE, runtime $RUN_TIME"
        
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/simple_locustfile.py \
            --host="$MT5_HOST:$MT5_PORT" \
            --users "$USERS" \
            --spawn-rate "$SPAWN_RATE" \
            --run-time "$RUN_TIME" \
            --headless \
            --csv="tests/reports/locust_simple_$(date +%Y%m%d_%H%M%S)"
    else
        print_info "Open http://localhost:8089 in your browser"
        print_info "Connecting to $MT5_HOST:$MT5_PORT"
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/simple_locustfile.py --host="$MT5_HOST:$MT5_PORT"
    fi
}

run_coverage() {
    print_info "Running tests with coverage..."
    
    uv run pytest unit/ \
        --cov=../server \
        --cov-report=html:reports/coverage_html \
        --cov-report=xml:reports/coverage.xml \
        --cov-report=term-missing \
        -v \
        -s \
        "$@"
    
    print_success "Coverage report generated in reports/coverage_html/"
}

run_all_tests() {
    print_info "Running all tests..."
    
    run_unit_tests "$@"
    run_integration_tests "$@"
    run_fuzz_tests "$@"
    run_e2e_tests "$@"
    
    print_success "All tests completed"
}

generate_html_report() {
    print_info "Running tests with HTML report..."
    
    uv run pytest unit/ integration/ \
        --html=reports/test_report.html \
        --self-contained-html \
        -v \
        -s \
        "$@"
    
    print_success "HTML report generated in reports/test_report.html"
}

main() {
    check_python
    
    TEST_TYPE="${1:-unit}"
    shift 2>/dev/null || true
    
    case "$TEST_TYPE" in
        unit)
            run_unit_tests "$@"
            ;;
        integration)
            run_integration_tests "$@"
            ;;
        fuzz)
            run_fuzz_tests "$@"
            ;;
        e2e)
            run_e2e_tests "$@"
            ;;
        stress)
            run_stress_tests "$@"
            ;;
        locust)
            run_locust "$@"
            ;;
        locust-simple)
            run_locust_simple "$@"
            ;;
        coverage)
            run_coverage "$@"
            ;;
        all)
            run_all_tests "$@"
            ;;
        html)
            generate_html_report "$@"
            ;;
        install)
            install_deps
            ;;
        *)
            echo "Usage: $0 [unit|integration|fuzz|e2e|stress|locust|locust-simple|coverage|all|html|install]"
            echo ""
            echo "Test Types:"
            echo "  unit          - Run unit tests"
            echo "  integration   - Run integration tests (requires Redis)"
            echo "  fuzz          - Run fuzz tests"
            echo "  e2e           - Run end-to-end tests (requires gRPC service)"
            echo "  stress        - Run stress tests (requires gRPC service)"
            echo "  locust        - Run full Locust load test (all APIs)"
            echo "  locust-simple - Run simple Locust load test (basic APIs only)"
            echo "  coverage      - Run unit tests with coverage report"
            echo "  all           - Run all tests (except stress)"
            echo "  html          - Run tests and generate HTML report"
            echo "  install       - Install test dependencies"
            echo ""
            echo "Locust Options:"
            echo "  ./run_tests.sh locust                    # Web UI mode"
            echo "  ./run_tests.sh locust --headless         # 50 users, 3 min (default)"
            echo "  ./run_tests.sh locust -h 100 20 5m       # 100 users, spawn rate 20, 5 min"
            echo "  ./run_tests.sh locust-simple --headless  # Simple test, 50 users, 3 min"
            echo ""
            echo "Environment Variables:"
            echo "  MT5_HOST     - gRPC host (default: AWS ELB)"
            echo "  MT5_PORT     - gRPC port (default: 9001)"
            echo "  USERS        - Number of users (default: 50)"
            echo "  SPAWN_RATE   - Spawn rate (default: 10)"
            echo "  RUN_TIME     - Run time (default: 3m)"
            exit 1
            ;;
    esac
}

main "$@"
