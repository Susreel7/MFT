// =============================================================================
// MFT Trading System - Position Sizing Service Implementation
// =============================================================================

#include "position_service.h"
#include "../utils/logger.h"

#define CPPHTTPLIB_OPENSSL_SUPPORT
#include <httplib.h>
#include <nlohmann/json.hpp>
#include <yaml-cpp/yaml.h>

#include <filesystem>
#include <csignal>

using json = nlohmann::json;

namespace mft::position {

// =============================================================================
// Constructor / Destructor
// =============================================================================

PositionService::PositionService(const PositionServiceConfig& config,
                                 std::shared_ptr<PositionSizer> sizer)
    : config_(config)
    , sizer_(std::move(sizer))
    , server_(std::make_unique<httplib::Server>())
{
    // Initialize state with defaults from config
    const auto& sizer_config = sizer_->get_config();
    state_.available_margin = sizer_config.total_capital * sizer_config.max_margin_usage;
    state_.last_updated = std::chrono::system_clock::now();
    
    setup_routes();
    LOG_INFO("PositionService initialized on port {}", config_.port);
}

PositionService::~PositionService() {
    stop();
}

// =============================================================================
// Start / Stop
// =============================================================================

void PositionService::start() {
    if (running_.load()) {
        LOG_WARN("PositionService already running");
        return;
    }
    
    running_ = true;
    
    server_thread_ = std::thread([this]() {
        LOG_INFO("Starting Position Sizing Service on {}:{}", 
                 config_.host, config_.port);
        
        if (!server_->listen(config_.host.c_str(), config_.port)) {
            LOG_ERROR("Failed to start server on {}:{}", config_.host, config_.port);
            running_ = false;
        }
    });
    
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
}

void PositionService::stop() {
    if (!running_.load()) {
        return;
    }
    
    LOG_INFO("Stopping PositionService...");
    running_ = false;
    server_->stop();
    
    if (server_thread_.joinable()) {
        server_thread_.join();
    }
    
    LOG_INFO("PositionService stopped");
}

// =============================================================================
// State Management
// =============================================================================

void PositionService::update_position_state(const PositionState& state) {
    std::lock_guard lock(state_mutex_);
    state_ = state;
    state_.last_updated = std::chrono::system_clock::now();
    LOG_DEBUG("Position state updated: positions={}, trades={}, pnl={:.2f}",
              state_.open_positions, state_.trades_today, state_.realized_pnl_today);
}

void PositionService::record_trade_result(bool win, double pnl) {
    std::lock_guard lock(state_mutex_);
    
    state_.trades_today++;
    state_.realized_pnl_today += pnl;
    
    if (win) {
        state_.consecutive_losses = 0;
    } else {
        state_.consecutive_losses++;
    }
    
    state_.last_updated = std::chrono::system_clock::now();
    
    LOG_INFO("Trade recorded: {} pnl={:.2f}, consecutive_losses={}",
             win ? "WIN" : "LOSS", pnl, state_.consecutive_losses);
}

void PositionService::reset_daily_state() {
    std::lock_guard lock(state_mutex_);
    
    state_.trades_today = 0;
    state_.realized_pnl_today = 0.0;
    // Keep consecutive_losses across days (configurable)
    state_.last_updated = std::chrono::system_clock::now();
    
    LOG_INFO("Daily state reset");
}

// =============================================================================
// Route Setup
// =============================================================================

void PositionService::setup_routes() {
    // Health & Status
    server_->Get("/health", [this](const httplib::Request& req, httplib::Response& res) {
        handle_health(req, res);
    });
    
    server_->Get("/status", [this](const httplib::Request& req, httplib::Response& res) {
        handle_status(req, res);
    });
    
    server_->Get("/metrics", [this](const httplib::Request& req, httplib::Response& res) {
        handle_metrics(req, res);
    });
    
    // Position Sizing
    server_->Post("/calculate", [this](const httplib::Request& req, httplib::Response& res) {
        handle_calculate(req, res);
    });
    
    server_->Get(R"(/margin/(\w+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_margin(req, res);
    });
    
    server_->Get("/constraints", [this](const httplib::Request& req, httplib::Response& res) {
        handle_constraints(req, res);
    });
    
    // State management
    server_->Post("/state/update", [this](const httplib::Request& req, httplib::Response& res) {
        handle_update_state(req, res);
    });
    
    server_->Post("/state/trade", [this](const httplib::Request& req, httplib::Response& res) {
        handle_record_trade(req, res);
    });
    
    server_->Post("/state/reset", [this](const httplib::Request& req, httplib::Response& res) {
        handle_reset_daily(req, res);
    });
    
    LOG_INFO("Routes configured for PositionService");
}

// =============================================================================
// Health & Status Handlers
// =============================================================================

void PositionService::handle_health(const httplib::Request& /*req*/, httplib::Response& res) {
    json response;
    response["status"] = "healthy";
    response["service"] = config_.service_name;
    response["version"] = config_.service_version;
    response["timestamp"] = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

void PositionService::handle_status(const httplib::Request& /*req*/, httplib::Response& res) {
    json response;
    response["service"] = config_.service_name;
    response["version"] = config_.service_version;
    
    // Current config
    const auto& cfg = sizer_->get_config();
    response["config"]["capital"] = cfg.total_capital;
    response["config"]["risk_per_trade"] = cfg.max_risk_per_trade;
    response["config"]["max_positions"] = cfg.max_open_positions;
    response["config"]["max_trades_per_day"] = cfg.max_trades_per_day;
    
    // Current state
    {
        std::lock_guard lock(state_mutex_);
        response["state"]["open_positions"] = state_.open_positions;
        response["state"]["trades_today"] = state_.trades_today;
        response["state"]["consecutive_losses"] = state_.consecutive_losses;
        response["state"]["realized_pnl_today"] = state_.realized_pnl_today;
        response["state"]["available_margin"] = state_.available_margin;
    }
    
    // Statistics
    const auto& stats = sizer_->get_stats();
    response["stats"]["calculations"] = stats.calculations.load();
    response["stats"]["valid_results"] = stats.valid_results.load();
    response["stats"]["rejected"] = stats.rejected.load();
    response["stats"]["iv_adjustments"] = stats.iv_adjustments.load();
    response["stats"]["loss_adjustments"] = stats.loss_adjustments.load();
    
    res.status = 200;
    res.set_content(response.dump(2), "application/json");
}

void PositionService::handle_metrics(const httplib::Request& /*req*/, httplib::Response& res) {
    const auto& stats = sizer_->get_stats();
    
    std::stringstream ss;
    
    ss << "# HELP position_calculations_total Total position size calculations\n";
    ss << "# TYPE position_calculations_total counter\n";
    ss << "position_calculations_total " << stats.calculations.load() << "\n";
    
    ss << "# HELP position_valid_results Valid calculation results\n";
    ss << "# TYPE position_valid_results counter\n";
    ss << "position_valid_results " << stats.valid_results.load() << "\n";
    
    ss << "# HELP position_rejected Rejected calculations\n";
    ss << "# TYPE position_rejected counter\n";
    ss << "position_rejected " << stats.rejected.load() << "\n";
    
    ss << "# HELP position_iv_adjustments IV adjustments applied\n";
    ss << "# TYPE position_iv_adjustments counter\n";
    ss << "position_iv_adjustments " << stats.iv_adjustments.load() << "\n";
    
    ss << "# HELP position_loss_adjustments Loss adjustments applied\n";
    ss << "# TYPE position_loss_adjustments counter\n";
    ss << "position_loss_adjustments " << stats.loss_adjustments.load() << "\n";
    
    {
        std::lock_guard lock(state_mutex_);
        ss << "# HELP position_open_positions Current open positions\n";
        ss << "# TYPE position_open_positions gauge\n";
        ss << "position_open_positions " << state_.open_positions << "\n";
        
        ss << "# HELP position_trades_today Trades today\n";
        ss << "# TYPE position_trades_today gauge\n";
        ss << "position_trades_today " << state_.trades_today << "\n";
        
        ss << "# HELP position_pnl_today Realized PnL today\n";
        ss << "# TYPE position_pnl_today gauge\n";
        ss << "position_pnl_today " << state_.realized_pnl_today << "\n";
    }
    
    res.status = 200;
    res.set_content(ss.str(), "text/plain");
}

// =============================================================================
// Calculate Handler
// =============================================================================

void PositionService::handle_calculate(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        // Build trade structure
        TradeStructure trade;
        
        // Parse spread type
        std::string spread_type = body.value("spread_type", "DEBIT_SPREAD");
        if (spread_type == "DEBIT_SPREAD") trade.spread_type = SpreadType::DEBIT_SPREAD;
        else if (spread_type == "CREDIT_SPREAD") trade.spread_type = SpreadType::CREDIT_SPREAD;
        else if (spread_type == "LONG_STRADDLE") trade.spread_type = SpreadType::LONG_STRADDLE;
        else if (spread_type == "IRON_CONDOR") trade.spread_type = SpreadType::IRON_CONDOR;
        else trade.spread_type = SpreadType::CUSTOM;
        
        trade.underlying = body.value("underlying", "NIFTY");
        trade.lot_size = body.value("lot_size", 25u);
        
        // Parse legs
        if (body.contains("legs") && body["legs"].is_array()) {
            for (const auto& leg_json : body["legs"]) {
                TradeStructure::Leg leg;
                leg.symbol = leg_json.value("symbol", "");
                leg.price = leg_json.value("price", 0.0);
                leg.quantity = leg_json.value("quantity", 0);
                leg.strike = leg_json.value("strike", 0.0);
                leg.option_type = leg_json.value("option_type", "");
                trade.legs.push_back(leg);
            }
        }
        
        // Pre-calculated values (optional)
        if (body.contains("max_loss")) {
            trade.max_loss = body["max_loss"].get<double>();
        }
        if (body.contains("max_profit")) {
            trade.max_profit = body["max_profit"].get<double>();
        }
        
        // Build market context
        MarketContext context = build_market_context(req);
        
        // Override from request body
        if (body.contains("iv_percentile")) {
            context.iv_percentile = body["iv_percentile"].get<double>();
        }
        if (body.contains("bid_quantity")) {
            context.bid_quantity = body["bid_quantity"].get<uint64_t>();
        }
        if (body.contains("ask_quantity")) {
            context.ask_quantity = body["ask_quantity"].get<uint64_t>();
        }
        
        LOG_INFO("Calculate request: {} {} legs, lot_size={}",
                 spread_type, trade.legs.size(), trade.lot_size);
        
        // Calculate
        auto result = sizer_->calculate_size(trade, context);
        
        // Build response
        json response;
        response["success"] = result.valid;
        
        if (result.valid) {
            response["lots"] = result.lots;
            response["quantity"] = result.quantity;
            response["max_loss_per_lot"] = result.max_loss_per_lot;
            response["total_max_loss"] = result.total_max_loss;
            response["risk_percent"] = result.risk_percent;
            response["estimated_margin"] = result.estimated_margin;
            response["margin_percent"] = result.margin_percent;
            response["base_lots"] = result.base_lots;
            
            // Adjustments
            response["adjustments"]["iv_applied"] = result.adjustments.iv_adjustment_applied;
            response["adjustments"]["iv_multiplier"] = result.adjustments.iv_multiplier;
            response["adjustments"]["loss_applied"] = result.adjustments.loss_adjustment_applied;
            response["adjustments"]["loss_multiplier"] = result.adjustments.loss_multiplier;
            response["adjustments"]["liquidity_limited"] = result.adjustments.liquidity_adjustment_applied;
            response["adjustments"]["margin_limited"] = result.adjustments.margin_limited;
            
            // Warnings
            response["warnings"] = result.warnings;
        } else {
            response["error"] = result.rejection_reason;
        }
        
        res.status = result.valid ? 200 : 400;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        LOG_ERROR("Calculate error: {}", e.what());
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

// =============================================================================
// Margin Handler
// =============================================================================

void PositionService::handle_margin(const httplib::Request& req, httplib::Response& res) {
    try {
        std::string instrument = req.matches[1];
        
        // Get lot size from query params or use default
        int lots = 1;
        if (req.has_param("lots")) {
            lots = std::stoi(req.get_param_value("lots"));
        }
        
        double spot_price = 0;
        if (req.has_param("spot")) {
            spot_price = std::stod(req.get_param_value("spot"));
        }
        
        // Simple margin estimate for an instrument
        // In reality, this would use SPAN calculator or broker API
        
        json response;
        response["instrument"] = instrument;
        response["lots"] = lots;
        
        // Rough margin estimates by instrument
        double margin_per_lot = 0;
        if (instrument == "NIFTY") {
            margin_per_lot = 100000;  // ~1L per lot
        } else if (instrument == "BANKNIFTY") {
            margin_per_lot = 150000;  // ~1.5L per lot
        } else if (instrument == "SENSEX") {
            margin_per_lot = 80000;   // ~80K per lot
        } else {
            margin_per_lot = 50000;   // Default
        }
        
        response["margin_per_lot"] = margin_per_lot;
        response["total_margin"] = margin_per_lot * lots;
        response["note"] = "Approximate margin - actual margin varies by strike and expiry";
        
        res.status = 200;
        res.set_content(response.dump(2), "application/json");
        
    } catch (const std::exception& e) {
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

// =============================================================================
// Constraints Handler
// =============================================================================

void PositionService::handle_constraints(const httplib::Request& /*req*/, httplib::Response& res) {
    MarketContext context;
    {
        std::lock_guard lock(state_mutex_);
        context.open_positions = state_.open_positions;
        context.trades_today = state_.trades_today;
        context.consecutive_losses = state_.consecutive_losses;
        context.realized_pnl_today = state_.realized_pnl_today;
        context.available_margin = state_.available_margin;
    }
    
    auto constraints = sizer_->get_current_constraints(context);
    
    json response;
    response["trading_allowed"] = constraints.trading_allowed;
    if (!constraints.trading_allowed) {
        response["block_reason"] = constraints.block_reason;
    }
    response["max_lots"] = constraints.max_lots;
    response["remaining_positions"] = constraints.remaining_positions;
    response["remaining_trades_today"] = constraints.remaining_trades_today;
    response["remaining_risk_budget"] = constraints.remaining_risk_budget;
    response["remaining_margin"] = constraints.remaining_margin;
    
    // Add config for reference
    const auto& cfg = sizer_->get_config();
    response["limits"]["max_open_positions"] = cfg.max_open_positions;
    response["limits"]["max_trades_per_day"] = cfg.max_trades_per_day;
    response["limits"]["pyramiding_allowed"] = cfg.pyramiding_allowed;
    response["limits"]["averaging_allowed"] = cfg.averaging_allowed;
    
    res.status = 200;
    res.set_content(response.dump(2), "application/json");
}

// =============================================================================
// State Management Handlers
// =============================================================================

void PositionService::handle_update_state(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        PositionState new_state;
        new_state.open_positions = body.value("open_positions", state_.open_positions);
        new_state.trades_today = body.value("trades_today", state_.trades_today);
        new_state.consecutive_losses = body.value("consecutive_losses", state_.consecutive_losses);
        new_state.realized_pnl_today = body.value("realized_pnl_today", state_.realized_pnl_today);
        new_state.available_margin = body.value("available_margin", state_.available_margin);
        new_state.used_margin = body.value("used_margin", state_.used_margin);
        
        update_position_state(new_state);
        
        json response;
        response["success"] = true;
        response["state"]["open_positions"] = new_state.open_positions;
        response["state"]["trades_today"] = new_state.trades_today;
        
        res.status = 200;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

void PositionService::handle_record_trade(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        bool win = body.value("win", false);
        double pnl = body.value("pnl", 0.0);
        
        record_trade_result(win, pnl);
        
        json response;
        response["success"] = true;
        response["result"] = win ? "WIN" : "LOSS";
        response["pnl"] = pnl;
        
        {
            std::lock_guard lock(state_mutex_);
            response["state"]["consecutive_losses"] = state_.consecutive_losses;
            response["state"]["trades_today"] = state_.trades_today;
            response["state"]["realized_pnl_today"] = state_.realized_pnl_today;
        }
        
        res.status = 200;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

void PositionService::handle_reset_daily(const httplib::Request& /*req*/, httplib::Response& res) {
    reset_daily_state();
    
    json response;
    response["success"] = true;
    response["message"] = "Daily state reset";
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

// =============================================================================
// Helpers
// =============================================================================

std::string PositionService::json_error(const std::string& message) {
    json response;
    response["success"] = false;
    response["error"] = message;
    return response.dump();
}

MarketContext PositionService::build_market_context(const httplib::Request& /*req*/) {
    MarketContext context;
    
    // Get current state
    {
        std::lock_guard lock(state_mutex_);
        context.open_positions = state_.open_positions;
        context.trades_today = state_.trades_today;
        context.consecutive_losses = state_.consecutive_losses;
        context.realized_pnl_today = state_.realized_pnl_today;
        context.available_margin = state_.available_margin;
        context.used_margin = state_.used_margin;
    }
    
    // Default market data (should be overridden by request)
    context.iv_percentile = 50.0;
    context.vix = 15.0;
    context.bid_quantity = 999999;
    context.ask_quantity = 999999;
    
    return context;
}

// =============================================================================
// Factory Function
// =============================================================================

std::unique_ptr<PositionService> create_position_service(const std::string& config_path) {
    PositionServiceConfig config;
    
    // Load from services_config.yaml
    std::string path = config_path.empty() ? "config/services_config.yaml" : config_path;
    if (std::filesystem::exists(path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(path);
            
            if (yaml["services"] && yaml["services"]["position_sizing"]) {
                auto svc = yaml["services"]["position_sizing"];
                if (svc["host"]) config.host = svc["host"].as<std::string>();
                if (svc["port"]) config.port = svc["port"].as<int>();
                if (svc["worker_threads"]) config.worker_threads = svc["worker_threads"].as<int>();
                if (svc["name"]) config.service_name = svc["name"].as<std::string>();
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load position service config: {}", e.what());
        }
    }
    
    // Override with environment variables
    if (const char* val = std::getenv("POSITION_HOST")) config.host = val;
    if (const char* val = std::getenv("POSITION_PORT")) config.port = std::stoi(val);
    
    // Create position sizer
    auto sizer = create_position_sizer("config/trading_config.yaml");
    
    return std::make_unique<PositionService>(config, std::move(sizer));
}

// =============================================================================
// Main Entry Point
// =============================================================================

static std::atomic<bool> g_running{true};
static PositionService* g_service = nullptr;

void signal_handler(int signum) {
    LOG_INFO("Received signal {}, shutting down...", signum);
    g_running = false;
    if (g_service) {
        g_service->stop();
    }
}

int position_service_main(int argc, char* argv[]) {
    utils::Logger::initMFT("mft-position-sizing");
    
    LOG_INFO("========================================");
    LOG_INFO("MFT Position Sizing Service");
    LOG_INFO("========================================");
    
    std::string config_path = "config/services_config.yaml";
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "--config" || arg == "-c") && i + 1 < argc) {
            config_path = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            std::cout << "MFT Position Sizing Service\n"
                      << "Usage: " << argv[0] << " [options]\n"
                      << "Options:\n"
                      << "  --config, -c PATH  Config file path\n"
                      << "  --help, -h         Show this help\n";
            return 0;
        }
    }
    
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
    
    try {
        auto service = create_position_service(config_path);
        g_service = service.get();
        
        service->start();
        
        LOG_INFO("Position Sizing Service is running. Press Ctrl+C to stop.");
        
        while (g_running.load() && service->is_running()) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
        
        service->stop();
        g_service = nullptr;
        
        LOG_INFO("Position Sizing Service stopped.");
        
    } catch (const std::exception& e) {
        LOG_CRITICAL("Fatal error: {}", e.what());
        return 1;
    }
    
    return 0;
}

} // namespace mft::position

