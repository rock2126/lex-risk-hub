#!/bin/bash
# MT5 Manager 测试运行脚本
# 
# 使用方法:
#   ./run_tests.sh [test_type] [options]
#
# 测试类型:
#   unit        - 运行单元测试
#   integration - 运行集成测试 (需要 Redis)
#   fuzz        - 运行模糊测试
#   e2e         - 运行端到端测试 (需要 gRPC 服务)
#   stress      - 运行压力测试 (需要 gRPC 服务)
#   all         - 运行所有测试 (除了 stress)
#   coverage    - 运行单元测试并生成覆盖率报告
#
# 环境变量:
#   MT5_HOST    - gRPC 服务地址 (默认: 127.0.0.1)
#   MT5_PORT    - gRPC 服务端口 (默认: 9001)
#
# 示例:
#   ./run_tests.sh unit
#   ./run_tests.sh e2e
#   ./run_tests.sh stress
#   MT5_HOST=localhost ./run_tests.sh e2e

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 打印带颜色的消息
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

# 检查 Python 环境
check_python() {
    if ! command -v python3 &> /dev/null; then
        print_error "Python3 not found!"
        exit 1
    fi
    
    # 检查虚拟环境
    if [ -z "$VIRTUAL_ENV" ]; then
        print_warning "Virtual environment not activated. Consider activating venv."
    fi
}

# 安装测试依赖
install_deps() {
    print_info "Installing test dependencies..."
    pip install -r requirements-test.txt -q
    print_success "Dependencies installed"
}

# 运行单元测试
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

# 运行集成测试
run_integration_tests() {
    print_info "Running integration tests..."
    
    # 检查 Redis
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

# 运行模糊测试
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

# 运行端到端测试
run_e2e_tests() {
    print_info "Running E2E tests..."
    
    # 默认使用远程服务器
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

# 运行压力测试
run_stress_tests() {
    print_info "Running stress tests..."
    
    # 默认使用远程服务器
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

# 运行 Locust 压力测试 (完整版 - 所有API)
run_locust() {
    print_info "Starting Locust load test (full)..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    USERS="${USERS:-50}"
    SPAWN_RATE="${SPAWN_RATE:-10}"
    RUN_TIME="${RUN_TIME:-3m}"
    
    # 无头模式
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
        # Web UI 模式
        print_info "Open http://localhost:8089 in your browser"
        print_info "Connecting to $MT5_HOST:$MT5_PORT"
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/locustfile.py --host="$MT5_HOST:$MT5_PORT"
    fi
}

# 运行简化版 Locust 压力测试 (基础API，用于快速验证)
run_locust_simple() {
    print_info "Starting Locust load test (simple)..."
    
    MT5_HOST="${MT5_HOST:-127.0.0.1}"
    MT5_PORT="${MT5_PORT:-9001}"
    USERS="${USERS:-50}"
    SPAWN_RATE="${SPAWN_RATE:-10}"
    RUN_TIME="${RUN_TIME:-3m}"
    
    # 无头模式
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
        # Web UI 模式
        print_info "Open http://localhost:8089 in your browser"
        print_info "Connecting to $MT5_HOST:$MT5_PORT"
        cd "$SCRIPT_DIR/.." && uv run locust -f tests/stress/simple_locustfile.py --host="$MT5_HOST:$MT5_PORT"
    fi
}

# 运行覆盖率测试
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

# 运行所有测试 (除了 stress)
run_all_tests() {
    print_info "Running all tests..."
    
    run_unit_tests "$@"
    run_integration_tests "$@"
    run_fuzz_tests "$@"
    run_e2e_tests "$@"
    
    print_success "All tests completed"
}

# 生成 HTML 测试报告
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

# 主函数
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
