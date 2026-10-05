// =============================================================================
// MFT Trading System - Market Simulator
// =============================================================================
// High-performance C++ market data simulator for testing
// =============================================================================

#pragma once

#include <string>
#include <vector>
#include <memory>
#include <atomic>
#include <chrono>
#include <random>
#include <unordered_map>
#include <functional>

namespace mft::testing {

// =============================================================================
// Enums & Configuration
// =============================================================================

enum class MarketScenario {
    NORMAL,
    VOLATILE,
    TRENDING_UP,
    TRENDING_DOWN,
    RANGE_BOUND,
    CRASH,
    SPIKE,
    EXPIRY_DAY
};

inline const char* to_string(MarketScenario s) {
    switch (s) {
        case MarketScenario::NORMAL: return "normal";
        case MarketScenario::VOLATILE: return "volatile";
        case MarketScenario::TRENDING_UP: return "trending_up";
        case MarketScenario::TRENDING_DOWN: return "trending_down";
        case MarketScenario::RANGE_BOUND: return "range_bound";
        case MarketScenario::CRASH: return "crash";
        case MarketScenario::SPIKE: return "spike";
        case MarketScenario::EXPIRY_DAY: return "expiry_day";
        default: return "unknown";
    }
}

struct ScenarioParams {
    // GBM parameters
    double annual_drift{0.10};
    double annual_volatility{0.15};
    
    // Jump parameters
    double jump_intensity{0.01};
    double jump_mean{0.0};
    double jump_std{0.02};
    
    // VIX range
    double vix_base{15.0};
    double vix_range{5.0};
    
    // Volume
    int64_t volume_base{100000};
    double volume_volatility{0.3};
    
    // Spread
    double spread_base_bps{5.0};
    double spread_volatility_bps{2.0};
};

struct InstrumentConfig {
    uint32_t token{0};
    double base_price{0};
    int lot_size{0};
    double tick_size{0.05};
    int strike_interval{50};
};

struct SimulatorConfig {
    std::string symbol{"NIFTY"};
    MarketScenario scenario{MarketScenario::NORMAL};
    int duration_minutes{60};
    double speed{1.0};
    int interval_seconds{5};
    bool publish_to_redis{true};
    bool generate_options{false};
    
    // Redis config
    std::string redis_host{"localhost"};
    int redis_port{6379};
    std::string redis_password;
};

// =============================================================================
// Data Structures
// =============================================================================

struct SimulatedTick {
    uint32_t instrument_token{0};
    std::chrono::system_clock::time_point timestamp;
    double last_price{0};
    double open{0};
    double high{0};
    double low{0};
    double close{0};
    int64_t volume{0};
    double change{0};
    double change_percent{0};
    double bid_price{0};
    int64_t bid_quantity{0};
    double ask_price{0};
    int64_t ask_quantity{0};
    int64_t oi{0};
    
    std::unordered_map<std::string, std::string> to_map() const;
};

struct SimulatedOption {
    uint32_t instrument_token{0};
    std::chrono::system_clock::time_point timestamp;
    double underlying_price{0};
    double strike{0};
    std::string expiry;
    std::string option_type;  // CE or PE
    double last_price{0};
    double bid_price{0};
    double ask_price{0};
    double iv{0};
    double delta{0};
    double gamma{0};
    double theta{0};
    double vega{0};
    int64_t oi{0};
    int64_t volume{0};
};

// =============================================================================
// Price Models
// =============================================================================

class GBMWithJumps {
public:
    explicit GBMWithJumps(const ScenarioParams& params, double dt = 1.0/252.0/78.0);
    
    double step(double price);
    std::vector<double> generate_path(double start_price, size_t steps);
    
private:
    ScenarioParams params_;
    double dt_;
    double drift_;
    double volatility_;
    
    std::mt19937 rng_;
    std::normal_distribution<double> normal_dist_;
    std::uniform_real_distribution<double> uniform_dist_;
};

class VIXSimulator {
public:
    explicit VIXSimulator(const ScenarioParams& params);
    
    double update(double price_return);
    double current() const { return vix_; }
    
private:
    ScenarioParams params_;
    double vix_;
    std::mt19937 rng_;
    std::normal_distribution<double> normal_dist_;
};

class VolumeSimulator {
public:
    explicit VolumeSimulator(const ScenarioParams& params);
    
    int64_t next(double price_change_pct);
    void reset() { candle_index_ = 0; }
    
private:
    ScenarioParams params_;
    size_t candle_index_{0};
    std::mt19937 rng_;
    std::lognormal_distribution<double> lognormal_dist_;
    
    static constexpr std::array<double, 31> INTRADAY_PATTERN = {
        1.5, 1.3, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.7, 0.6,
        0.6, 0.6, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.6, 0.6,
        0.7, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.8
    };
};

// =============================================================================
// Options Chain Generator
// =============================================================================

class OptionsChainGenerator {
public:
    explicit OptionsChainGenerator(const InstrumentConfig& config, int expiry_days = 7);
    
    std::vector<SimulatedOption> generate(
        double spot_price,
        double vix,
        std::chrono::system_clock::time_point timestamp,
        int num_strikes = 15
    );
    
private:
    double black_scholes_price(
        double S, double K, double T, double r, double sigma, bool is_call);
    
    struct Greeks {
        double delta, gamma, theta, vega;
    };
    
    Greeks calculate_greeks(
        double S, double K, double T, double r, double sigma, bool is_call);
    
    InstrumentConfig config_;
    int expiry_days_;
    std::mt19937 rng_;
};

// =============================================================================
// Market Simulator
// =============================================================================

class MarketSimulator {
public:
    using TickCallback = std::function<void(const SimulatedTick&)>;
    using OptionsCallback = std::function<void(const std::vector<SimulatedOption>&)>;
    
    explicit MarketSimulator(const SimulatorConfig& config);
    ~MarketSimulator();
    
    // Non-copyable
    MarketSimulator(const MarketSimulator&) = delete;
    MarketSimulator& operator=(const MarketSimulator&) = delete;
    
    // =========================================================================
    // Control
    // =========================================================================
    
    bool start();
    void stop();
    void pause();
    void resume();
    
    bool is_running() const { return running_; }
    
    // =========================================================================
    // Data Generation
    // =========================================================================
    
    SimulatedTick generate_tick();
    std::vector<SimulatedOption> generate_options_chain();
    
    // =========================================================================
    // State
    // =========================================================================
    
    double current_price() const { return current_price_; }
    double current_vix() const { return current_vix_; }
    double session_high() const { return session_high_; }
    double session_low() const { return session_low_; }
    uint64_t ticks_generated() const { return ticks_generated_; }
    
    void reset_session();
    
    // =========================================================================
    // Callbacks
    // =========================================================================
    
    void on_tick(TickCallback callback);
    void on_options(OptionsCallback callback);
    
private:
    void run_loop();
    void publish_tick(const SimulatedTick& tick);
    
    SimulatorConfig config_;
    InstrumentConfig instrument_;
    ScenarioParams params_;
    
    std::unique_ptr<GBMWithJumps> price_model_;
    std::unique_ptr<VIXSimulator> vix_sim_;
    std::unique_ptr<VolumeSimulator> volume_sim_;
    std::unique_ptr<OptionsChainGenerator> options_gen_;
    
    // State
    double current_price_{0};
    double prev_price_{0};
    double session_open_{0};
    double session_high_{0};
    double session_low_{0};
    double current_vix_{0};
    std::atomic<uint64_t> ticks_generated_{0};
    
    // Control
    std::atomic<bool> running_{false};
    std::atomic<bool> paused_{false};
    std::thread sim_thread_;
    
    // Redis
    struct RedisImpl;
    std::unique_ptr<RedisImpl> redis_;
    
    // Callbacks
    TickCallback tick_callback_;
    OptionsCallback options_callback_;
    std::mutex callback_mutex_;
    
    // RNG
    std::mt19937 rng_;
};

// =============================================================================
// Factory & Config Loading
// =============================================================================

ScenarioParams get_scenario_params(MarketScenario scenario);
InstrumentConfig get_instrument_config(const std::string& symbol);
SimulatorConfig load_simulator_config(const std::string& config_path);

} // namespace mft::testing

