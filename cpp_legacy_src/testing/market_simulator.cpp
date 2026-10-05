// =============================================================================
// MFT Trading System - Market Simulator Implementation
// =============================================================================

#include "market_simulator.h"

#include <spdlog/spdlog.h>
#include <hiredis/hiredis.h>

#include <cmath>
#include <algorithm>
#include <iomanip>
#include <sstream>

namespace mft::testing {

// =============================================================================
// SimulatedTick Implementation
// =============================================================================

std::unordered_map<std::string, std::string> SimulatedTick::to_map() const {
    auto time_t = std::chrono::system_clock::to_time_t(timestamp);
    std::stringstream ts_ss;
    ts_ss << std::put_time(std::localtime(&time_t), "%Y-%m-%dT%H:%M:%S");
    
    return {
        {"instrument_token", std::to_string(instrument_token)},
        {"timestamp", ts_ss.str()},
        {"last_price", std::to_string(last_price)},
        {"open", std::to_string(open)},
        {"high", std::to_string(high)},
        {"low", std::to_string(low)},
        {"close", std::to_string(close)},
        {"volume", std::to_string(volume)},
        {"change", std::to_string(change)},
        {"change_percent", std::to_string(change_percent)},
        {"bid_price", std::to_string(bid_price)},
        {"bid_quantity", std::to_string(bid_quantity)},
        {"ask_price", std::to_string(ask_price)},
        {"ask_quantity", std::to_string(ask_quantity)},
        {"oi", std::to_string(oi)}
    };
}

// =============================================================================
// GBMWithJumps Implementation
// =============================================================================

GBMWithJumps::GBMWithJumps(const ScenarioParams& params, double dt)
    : params_(params)
    , dt_(dt)
    , drift_(params.annual_drift * dt)
    , volatility_(params.annual_volatility * std::sqrt(dt))
    , rng_(std::random_device{}())
    , normal_dist_(0.0, 1.0)
    , uniform_dist_(0.0, 1.0) {}

double GBMWithJumps::step(double price) {
    // GBM component
    double dW = normal_dist_(rng_);
    double gbm_return = drift_ + volatility_ * dW;
    
    // Jump component
    double jump = 0.0;
    if (uniform_dist_(rng_) < params_.jump_intensity) {
        std::normal_distribution<double> jump_dist(params_.jump_mean, params_.jump_std);
        jump = jump_dist(rng_);
    }
    
    // New price
    double total_return = gbm_return + jump;
    return price * std::exp(total_return);
}

std::vector<double> GBMWithJumps::generate_path(double start_price, size_t steps) {
    std::vector<double> prices;
    prices.reserve(steps + 1);
    prices.push_back(start_price);
    
    double price = start_price;
    for (size_t i = 0; i < steps; ++i) {
        price = step(price);
        prices.push_back(price);
    }
    
    return prices;
}

// =============================================================================
// VIXSimulator Implementation
// =============================================================================

VIXSimulator::VIXSimulator(const ScenarioParams& params)
    : params_(params)
    , vix_(params.vix_base)
    , rng_(std::random_device{}())
    , normal_dist_(0.0, 0.5) {}

double VIXSimulator::update(double price_return) {
    // VIX tends to increase with negative returns
    double vix_change = -price_return * 50.0;
    vix_change += normal_dist_(rng_);
    
    vix_ += vix_change;
    
    // Keep within bounds
    double vix_min = params_.vix_base - params_.vix_range;
    double vix_max = params_.vix_base + params_.vix_range;
    vix_ = std::clamp(vix_, vix_min, vix_max);
    
    return vix_;
}

// =============================================================================
// VolumeSimulator Implementation
// =============================================================================

VolumeSimulator::VolumeSimulator(const ScenarioParams& params)
    : params_(params)
    , rng_(std::random_device{}())
    , lognormal_dist_(0.0, params.volume_volatility) {}

int64_t VolumeSimulator::next(double price_change_pct) {
    // Base volume with intraday pattern
    size_t pattern_idx = candle_index_ % INTRADAY_PATTERN.size();
    double pattern_mult = INTRADAY_PATTERN[pattern_idx];
    
    double base = static_cast<double>(params_.volume_base) * pattern_mult;
    
    // Higher volume on larger moves
    double move_mult = 1.0 + std::abs(price_change_pct) * 5.0;
    
    // Random variation
    double random_mult = lognormal_dist_(rng_);
    
    int64_t volume = static_cast<int64_t>(base * move_mult * random_mult);
    
    ++candle_index_;
    return volume;
}

// =============================================================================
// OptionsChainGenerator Implementation
// =============================================================================

OptionsChainGenerator::OptionsChainGenerator(const InstrumentConfig& config, int expiry_days)
    : config_(config)
    , expiry_days_(expiry_days)
    , rng_(std::random_device{}()) {}

// Standard normal CDF approximation
static double norm_cdf(double x) {
    return 0.5 * std::erfc(-x * M_SQRT1_2);
}

// Standard normal PDF
static double norm_pdf(double x) {
    return std::exp(-0.5 * x * x) / std::sqrt(2.0 * M_PI);
}

double OptionsChainGenerator::black_scholes_price(
    double S, double K, double T, double r, double sigma, bool is_call) {
    
    if (T <= 0) {
        return is_call ? std::max(0.0, S - K) : std::max(0.0, K - S);
    }
    
    double d1 = (std::log(S / K) + (r + sigma * sigma / 2.0) * T) / (sigma * std::sqrt(T));
    double d2 = d1 - sigma * std::sqrt(T);
    
    if (is_call) {
        return S * norm_cdf(d1) - K * std::exp(-r * T) * norm_cdf(d2);
    } else {
        return K * std::exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1);
    }
}

OptionsChainGenerator::Greeks OptionsChainGenerator::calculate_greeks(
    double S, double K, double T, double r, double sigma, bool is_call) {
    
    Greeks greeks{0, 0, 0, 0};
    
    if (T <= 0) return greeks;
    
    double sqrt_T = std::sqrt(T);
    double d1 = (std::log(S / K) + (r + sigma * sigma / 2.0) * T) / (sigma * sqrt_T);
    double d2 = d1 - sigma * sqrt_T;
    
    // Delta
    greeks.delta = is_call ? norm_cdf(d1) : norm_cdf(d1) - 1.0;
    
    // Gamma
    greeks.gamma = norm_pdf(d1) / (S * sigma * sqrt_T);
    
    // Theta (per day)
    double theta = -(S * norm_pdf(d1) * sigma) / (2.0 * sqrt_T);
    if (is_call) {
        theta -= r * K * std::exp(-r * T) * norm_cdf(d2);
    } else {
        theta += r * K * std::exp(-r * T) * norm_cdf(-d2);
    }
    greeks.theta = theta / 365.0;
    
    // Vega (per 1% move)
    greeks.vega = S * sqrt_T * norm_pdf(d1) / 100.0;
    
    return greeks;
}

std::vector<SimulatedOption> OptionsChainGenerator::generate(
    double spot_price,
    double vix,
    std::chrono::system_clock::time_point timestamp,
    int num_strikes) {
    
    std::vector<SimulatedOption> options;
    options.reserve(num_strikes * 2);
    
    // ATM strike
    double atm_strike = std::round(spot_price / config_.strike_interval) * config_.strike_interval;
    
    // Time to expiry
    double T = static_cast<double>(expiry_days_) / 365.0;
    double r = 0.07;  // Risk-free rate
    double base_iv = vix / 100.0;
    
    std::lognormal_distribution<double> lognormal(0.0, 0.3);
    
    for (int i = -num_strikes / 2; i <= num_strikes / 2; ++i) {
        double strike = atm_strike + i * config_.strike_interval;
        
        for (bool is_call : {true, false}) {
            // IV smile
            double moneyness = std::abs(spot_price - strike) / spot_price;
            double iv = base_iv * (1.0 + moneyness * 0.5);
            
            // Price
            double price = black_scholes_price(spot_price, strike, T, r, iv, is_call);
            price = std::max(0.05, price);
            
            // Greeks
            auto greeks = calculate_greeks(spot_price, strike, T, r, iv, is_call);
            
            // Bid-ask
            double spread_pct = 0.02 * (1.0 + moneyness);
            double bid = price * (1.0 - spread_pct);
            double ask = price * (1.0 + spread_pct);
            
            // OI & Volume
            double oi_mult = 1.0 / (1.0 + moneyness * 2.0);
            int64_t oi = static_cast<int64_t>(1000000.0 * oi_mult * lognormal(rng_));
            int64_t volume = static_cast<int64_t>(oi * 0.1 * lognormal(rng_));
            
            // Token
            uint32_t opt_token = config_.token + static_cast<uint32_t>(strike) * 10 + (is_call ? 1 : 2);
            
            SimulatedOption opt;
            opt.instrument_token = opt_token;
            opt.timestamp = timestamp;
            opt.underlying_price = spot_price;
            opt.strike = strike;
            opt.option_type = is_call ? "CE" : "PE";
            opt.last_price = std::round(price * 100.0) / 100.0;
            opt.bid_price = std::round(bid * 100.0) / 100.0;
            opt.ask_price = std::round(ask * 100.0) / 100.0;
            opt.iv = std::round(iv * 10000.0) / 100.0;
            opt.delta = std::round(greeks.delta * 10000.0) / 10000.0;
            opt.gamma = std::round(greeks.gamma * 1000000.0) / 1000000.0;
            opt.theta = std::round(greeks.theta * 100.0) / 100.0;
            opt.vega = std::round(greeks.vega * 100.0) / 100.0;
            opt.oi = oi;
            opt.volume = volume;
            
            options.push_back(opt);
        }
    }
    
    return options;
}

// =============================================================================
// MarketSimulator Redis Implementation
// =============================================================================

struct MarketSimulator::RedisImpl {
    redisContext* ctx{nullptr};
    bool connected{false};
    
    bool connect(const std::string& host, int port, const std::string& password) {
        ctx = redisConnect(host.c_str(), port);
        if (ctx == nullptr || ctx->err) {
            if (ctx) {
                spdlog::error("[Simulator] Redis error: {}", ctx->errstr);
                redisFree(ctx);
                ctx = nullptr;
            }
            return false;
        }
        
        if (!password.empty()) {
            auto reply = static_cast<redisReply*>(
                redisCommand(ctx, "AUTH %s", password.c_str()));
            if (reply) freeReplyObject(reply);
        }
        
        connected = true;
        return true;
    }
    
    void disconnect() {
        if (ctx) {
            redisFree(ctx);
            ctx = nullptr;
        }
        connected = false;
    }
    
    bool publish(const std::string& stream, const std::unordered_map<std::string, std::string>& data) {
        if (!connected) return false;
        
        std::stringstream cmd;
        cmd << "XADD " << stream << " MAXLEN ~ 100000 * ";
        for (const auto& [k, v] : data) {
            cmd << k << " " << v << " ";
        }
        
        auto reply = static_cast<redisReply*>(redisCommand(ctx, cmd.str().c_str()));
        bool success = reply && reply->type != REDIS_REPLY_ERROR;
        if (reply) freeReplyObject(reply);
        return success;
    }
};

// =============================================================================
// MarketSimulator Implementation
// =============================================================================

MarketSimulator::MarketSimulator(const SimulatorConfig& config)
    : config_(config)
    , instrument_(get_instrument_config(config.symbol))
    , params_(get_scenario_params(config.scenario))
    , rng_(std::random_device{}()) {
    
    // Initialize models
    price_model_ = std::make_unique<GBMWithJumps>(params_);
    vix_sim_ = std::make_unique<VIXSimulator>(params_);
    volume_sim_ = std::make_unique<VolumeSimulator>(params_);
    options_gen_ = std::make_unique<OptionsChainGenerator>(instrument_);
    
    // Initialize state
    current_price_ = instrument_.base_price;
    prev_price_ = current_price_;
    session_open_ = current_price_;
    session_high_ = current_price_;
    session_low_ = current_price_;
    current_vix_ = params_.vix_base;
    
    // Initialize Redis
    redis_ = std::make_unique<RedisImpl>();
}

MarketSimulator::~MarketSimulator() {
    stop();
    if (redis_) {
        redis_->disconnect();
    }
}

bool MarketSimulator::start() {
    if (running_) return true;
    
    // Connect to Redis
    if (config_.publish_to_redis) {
        if (!redis_->connect(config_.redis_host, config_.redis_port, config_.redis_password)) {
            spdlog::warn("[Simulator] Redis not available, continuing without publishing");
        }
    }
    
    running_ = true;
    paused_ = false;
    
    sim_thread_ = std::thread(&MarketSimulator::run_loop, this);
    
    spdlog::info("[Simulator] Started: {} scenario={}", 
                config_.symbol, to_string(config_.scenario));
    return true;
}

void MarketSimulator::stop() {
    running_ = false;
    paused_ = false;
    
    if (sim_thread_.joinable()) {
        sim_thread_.join();
    }
}

void MarketSimulator::pause() {
    paused_ = true;
}

void MarketSimulator::resume() {
    paused_ = false;
}

SimulatedTick MarketSimulator::generate_tick() {
    // Update price
    prev_price_ = current_price_;
    current_price_ = price_model_->step(current_price_);
    
    // Round to tick size
    current_price_ = std::round(current_price_ / instrument_.tick_size) * instrument_.tick_size;
    
    // Update session stats
    session_high_ = std::max(session_high_, current_price_);
    session_low_ = std::min(session_low_, current_price_);
    
    // Calculate changes
    double price_return = (current_price_ - prev_price_) / prev_price_;
    double change = current_price_ - session_open_;
    double change_pct = (change / session_open_) * 100.0;
    
    // Update VIX
    current_vix_ = vix_sim_->update(price_return);
    
    // Generate volume
    int64_t volume = volume_sim_->next(price_return * 100.0);
    
    // Bid-ask spread
    std::normal_distribution<double> spread_dist(params_.spread_base_bps, params_.spread_volatility_bps);
    double spread_bps = spread_dist(rng_);
    double spread = current_price_ * spread_bps / 10000.0;
    
    // Quantities
    std::lognormal_distribution<double> qty_dist(8.0, 1.0);
    
    SimulatedTick tick;
    tick.instrument_token = instrument_.token;
    tick.timestamp = std::chrono::system_clock::now();
    tick.last_price = std::round(current_price_ * 100.0) / 100.0;
    tick.open = std::round(session_open_ * 100.0) / 100.0;
    tick.high = std::round(session_high_ * 100.0) / 100.0;
    tick.low = std::round(session_low_ * 100.0) / 100.0;
    tick.close = tick.last_price;
    tick.volume = volume;
    tick.change = std::round(change * 100.0) / 100.0;
    tick.change_percent = std::round(change_pct * 100.0) / 100.0;
    tick.bid_price = std::round((current_price_ - spread / 2.0) * 100.0) / 100.0;
    tick.bid_quantity = static_cast<int64_t>(qty_dist(rng_));
    tick.ask_price = std::round((current_price_ + spread / 2.0) * 100.0) / 100.0;
    tick.ask_quantity = static_cast<int64_t>(qty_dist(rng_));
    tick.oi = static_cast<int64_t>(std::lognormal_distribution<double>(14.0, 0.5)(rng_));
    
    ++ticks_generated_;
    return tick;
}

std::vector<SimulatedOption> MarketSimulator::generate_options_chain() {
    return options_gen_->generate(
        current_price_,
        current_vix_,
        std::chrono::system_clock::now()
    );
}

void MarketSimulator::reset_session() {
    session_open_ = current_price_;
    session_high_ = current_price_;
    session_low_ = current_price_;
    volume_sim_->reset();
}

void MarketSimulator::on_tick(TickCallback callback) {
    std::lock_guard lock(callback_mutex_);
    tick_callback_ = std::move(callback);
}

void MarketSimulator::on_options(OptionsCallback callback) {
    std::lock_guard lock(callback_mutex_);
    options_callback_ = std::move(callback);
}

void MarketSimulator::run_loop() {
    int ticks_per_minute = 60 / config_.interval_seconds;
    int total_ticks = config_.duration_minutes * ticks_per_minute;
    int options_interval = ticks_per_minute;  // Every minute
    
    for (int i = 0; i < total_ticks && running_; ++i) {
        // Pause handling
        while (paused_ && running_) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        
        if (!running_) break;
        
        // Generate tick
        auto tick = generate_tick();
        
        // Publish to Redis
        if (redis_->connected) {
            redis_->publish("mft:ticks", tick.to_map());
        }
        
        // Tick callback
        {
            std::lock_guard lock(callback_mutex_);
            if (tick_callback_) {
                tick_callback_(tick);
            }
        }
        
        // Generate options periodically
        if (config_.generate_options && i % options_interval == 0) {
            auto options = generate_options_chain();
            
            std::lock_guard lock(callback_mutex_);
            if (options_callback_) {
                options_callback_(options);
            }
        }
        
        // Speed control
        if (config_.speed > 0) {
            auto sleep_ms = static_cast<int>(config_.interval_seconds * 1000.0 / config_.speed);
            std::this_thread::sleep_for(std::chrono::milliseconds(sleep_ms));
        }
    }
    
    running_ = false;
    spdlog::info("[Simulator] Completed: {} ticks generated", ticks_generated_.load());
}

void MarketSimulator::publish_tick(const SimulatedTick& tick) {
    if (redis_->connected) {
        redis_->publish("mft:ticks", tick.to_map());
    }
}

// =============================================================================
// Factory Functions
// =============================================================================

ScenarioParams get_scenario_params(MarketScenario scenario) {
    switch (scenario) {
        case MarketScenario::VOLATILE:
            return {0.0, 0.35, 0.02, 0.0, 0.03, 22.0, 8.0, 100000, 0.3, 10.0, 2.0};
        case MarketScenario::TRENDING_UP:
            return {0.30, 0.12, 0.003, 0.0, 0.02, 12.0, 2.0, 100000, 0.3, 5.0, 2.0};
        case MarketScenario::TRENDING_DOWN:
            return {-0.25, 0.20, 0.01, 0.0, 0.02, 18.0, 5.0, 100000, 0.3, 5.0, 2.0};
        case MarketScenario::RANGE_BOUND:
            return {0.0, 0.10, 0.002, 0.0, 0.02, 13.0, 2.0, 100000, 0.3, 5.0, 2.0};
        case MarketScenario::CRASH:
            return {-0.80, 0.50, 0.05, -0.02, 0.04, 35.0, 15.0, 100000, 0.3, 25.0, 5.0};
        case MarketScenario::SPIKE:
            return {0.60, 0.40, 0.03, 0.01, 0.03, 25.0, 10.0, 100000, 0.3, 10.0, 3.0};
        case MarketScenario::EXPIRY_DAY:
            return {0.0, 0.25, 0.015, 0.0, 0.02, 18.0, 6.0, 200000, 0.5, 5.0, 2.0};
        case MarketScenario::NORMAL:
        default:
            return {0.10, 0.15, 0.005, 0.0, 0.02, 14.0, 3.0, 100000, 0.3, 5.0, 2.0};
    }
}

InstrumentConfig get_instrument_config(const std::string& symbol) {
    if (symbol == "BANKNIFTY") {
        return {260105, 48000.0, 15, 0.05, 100};
    } else if (symbol == "FINNIFTY") {
        return {257801, 21000.0, 25, 0.05, 50};
    } else {
        // Default NIFTY
        return {256265, 22500.0, 50, 0.05, 50};
    }
}

} // namespace mft::testing

