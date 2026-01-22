// =============================================================================
// MFT Trading System - Position Sizing Engine Implementation
// =============================================================================

#include "position_sizer.h"
#include "../utils/logger.h"

#include <yaml-cpp/yaml.h>
#include <cmath>
#include <algorithm>
#include <filesystem>

namespace mft::position {

// =============================================================================
// Constructor
// =============================================================================

PositionSizer::PositionSizer(const PositionSizerConfig& config)
    : config_(config)
{
    LOG_INFO("PositionSizer initialized: capital={}, risk_per_trade={:.2f}%", 
             config_.total_capital, config_.max_risk_per_trade * 100);
}

// =============================================================================
// Main Calculation
// =============================================================================

PositionSizeResult PositionSizer::calculate_size(const TradeStructure& trade,
                                                  const MarketContext& context) {
    std::lock_guard lock(mutex_);
    stats_.calculations++;
    
    PositionSizeResult result;
    result.timestamp = std::chrono::system_clock::now();
    
    // Check if trading is allowed
    if (!can_open_position(context)) {
        result.valid = false;
        result.rejection_reason = "Trading not allowed - position limits reached";
        stats_.rejected++;
        LOG_WARN("Position sizing rejected: {}", result.rejection_reason);
        return result;
    }
    
    // Calculate max loss per lot
    result.max_loss_per_lot = trade.calculate_max_loss_per_lot() * trade.lot_size;
    
    if (result.max_loss_per_lot <= 0) {
        result.valid = false;
        result.rejection_reason = "Invalid max loss calculation";
        stats_.rejected++;
        return result;
    }
    
    // Calculate base lots using fixed fractional method
    result.base_lots = calculate_base_lots(result.max_loss_per_lot);
    int lots = result.base_lots;
    
    LOG_DEBUG("Base calculation: max_loss_per_lot={:.2f}, base_lots={}", 
              result.max_loss_per_lot, lots);
    
    // Apply adjustments
    // 1. IV Adjustment
    lots = apply_iv_adjustment(lots, context.iv_percentile, result.adjustments);
    
    // 2. Consecutive Loss Adjustment
    lots = apply_loss_adjustment(lots, context.consecutive_losses, result.adjustments);
    
    // 3. Liquidity Adjustment
    lots = apply_liquidity_adjustment(lots, context, trade.lot_size, result.adjustments);
    
    // 4. Estimate margin and apply constraint
    auto margin_est = estimate_margin(trade, 0, 1);  // Per lot
    lots = apply_margin_constraint(lots, margin_est.total_margin,
                                   context.available_margin, result.adjustments);
    
    // Apply hard limits
    lots = std::max(lots, config_.min_lots);
    lots = std::min(lots, config_.max_lots);
    
    // Final validation
    if (lots <= 0) {
        result.valid = false;
        result.rejection_reason = "Calculated lots is zero after adjustments";
        stats_.rejected++;
        return result;
    }
    
    // Populate result
    result.valid = true;
    result.lots = lots;
    result.quantity = lots * trade.lot_size;
    result.total_max_loss = result.max_loss_per_lot * lots;
    result.risk_amount = config_.total_capital * config_.max_risk_per_trade;
    result.risk_percent = (result.total_max_loss / config_.total_capital) * 100;
    
    // Margin calculations
    result.estimated_margin = margin_est.total_margin * lots;
    result.margin_percent = (result.estimated_margin / config_.total_capital) * 100;
    
    // Add warnings if adjustments were applied
    if (result.adjustments.iv_adjustment_applied) {
        result.warnings.push_back(fmt::format(
            "IV adjustment applied: {}x (IV percentile: {:.0f})", 
            result.adjustments.iv_multiplier, context.iv_percentile));
    }
    if (result.adjustments.loss_adjustment_applied) {
        result.warnings.push_back(fmt::format(
            "Loss adjustment applied: {}x ({} consecutive losses)",
            result.adjustments.loss_multiplier, context.consecutive_losses));
    }
    if (result.adjustments.liquidity_adjustment_applied) {
        result.warnings.push_back(fmt::format(
            "Liquidity limited to {} lots", result.adjustments.liquidity_max_lots));
    }
    if (result.adjustments.margin_limited) {
        result.warnings.push_back(fmt::format(
            "Margin limited to {} lots", result.adjustments.margin_max_lots));
    }
    
    stats_.valid_results++;
    
    LOG_INFO("Position size calculated: {} lots ({} qty), max_loss={:.2f}, risk={:.2f}%",
             result.lots, result.quantity, result.total_max_loss, result.risk_percent);
    
    return result;
}

PositionSizeResult PositionSizer::calculate_base_size(const TradeStructure& trade) {
    // Calculate without market context (no adjustments)
    MarketContext default_context;
    default_context.iv_percentile = 50.0;
    default_context.consecutive_losses = 0;
    default_context.available_margin = config_.total_capital * config_.max_margin_usage;
    default_context.bid_quantity = 999999;
    default_context.ask_quantity = 999999;
    
    return calculate_size(trade, default_context);
}

// =============================================================================
// Base Lots Calculation
// =============================================================================

int PositionSizer::calculate_base_lots(double max_loss_per_lot) {
    // Fixed fractional method:
    // max_loss = capital × risk_fraction
    // lots = floor(max_loss / max_loss_per_lot)
    
    double risk_amount = config_.total_capital * config_.max_risk_per_trade;
    int lots = static_cast<int>(std::floor(risk_amount / max_loss_per_lot));
    
    return std::max(lots, 0);
}

// =============================================================================
// Adjustment Methods
// =============================================================================

int PositionSizer::apply_iv_adjustment(int lots, double iv_percentile,
                                        PositionSizeResult::Adjustments& adj) {
    if (iv_percentile > config_.high_iv_percentile_threshold) {
        adj.iv_adjustment_applied = true;
        adj.iv_multiplier = config_.high_iv_size_multiplier;
        
        int adjusted = static_cast<int>(std::floor(lots * adj.iv_multiplier));
        
        LOG_DEBUG("IV adjustment: {} -> {} lots (IV percentile: {:.0f})",
                  lots, adjusted, iv_percentile);
        
        stats_.iv_adjustments++;
        return std::max(adjusted, config_.min_lots);
    }
    
    adj.iv_multiplier = 1.0;
    return lots;
}

int PositionSizer::apply_loss_adjustment(int lots, int consecutive_losses,
                                          PositionSizeResult::Adjustments& adj) {
    if (consecutive_losses >= config_.consecutive_loss_threshold) {
        adj.loss_adjustment_applied = true;
        adj.loss_multiplier = config_.consecutive_loss_multiplier;
        
        int adjusted = static_cast<int>(std::floor(lots * adj.loss_multiplier));
        
        LOG_DEBUG("Loss adjustment: {} -> {} lots ({} consecutive losses)",
                  lots, adjusted, consecutive_losses);
        
        stats_.loss_adjustments++;
        return std::max(adjusted, config_.min_lots);
    }
    
    adj.loss_multiplier = 1.0;
    return lots;
}

int PositionSizer::apply_liquidity_adjustment(int lots, const MarketContext& context,
                                               uint32_t lot_size,
                                               PositionSizeResult::Adjustments& adj) {
    // Calculate available liquidity (use smaller of bid/ask)
    uint64_t available_qty = std::min(context.bid_quantity, context.ask_quantity);
    
    if (available_qty == 0) {
        // No liquidity data - use a warning but don't restrict
        adj.liquidity_adjustment_applied = false;
        return lots;
    }
    
    // Max order size = available_liquidity / divisor
    uint64_t max_qty = static_cast<uint64_t>(available_qty / config_.liquidity_divisor);
    int max_lots = static_cast<int>(max_qty / lot_size);
    
    adj.liquidity_max_lots = max_lots;
    
    if (lots > max_lots && max_lots > 0) {
        adj.liquidity_adjustment_applied = true;
        
        LOG_DEBUG("Liquidity adjustment: {} -> {} lots (visible: {} qty)",
                  lots, max_lots, available_qty);
        
        stats_.liquidity_adjustments++;
        return std::max(max_lots, config_.min_lots);
    }
    
    return lots;
}

int PositionSizer::apply_margin_constraint(int lots, double margin_per_lot,
                                            double available_margin,
                                            PositionSizeResult::Adjustments& adj) {
    if (margin_per_lot <= 0 || available_margin <= 0) {
        return lots;
    }
    
    // Calculate max lots based on margin
    int max_lots = static_cast<int>(std::floor(available_margin / margin_per_lot));
    
    adj.margin_max_lots = max_lots;
    
    if (lots > max_lots) {
        adj.margin_limited = true;
        
        LOG_DEBUG("Margin constraint: {} -> {} lots (available: {:.2f})",
                  lots, max_lots, available_margin);
        
        stats_.margin_limited++;
        return std::max(max_lots, 0);  // Can be 0 if insufficient margin
    }
    
    return lots;
}

// =============================================================================
// Margin Estimation
// =============================================================================

MarginEstimate PositionSizer::estimate_margin(const TradeStructure& trade,
                                               double spot_price,
                                               int lots) {
    MarginEstimate estimate;
    
    // Simplified margin calculation
    // Real margin should come from broker API or SPAN calculator
    
    double total_premium = 0.0;
    bool has_short_option = false;
    
    for (const auto& leg : trade.legs) {
        if (leg.quantity < 0) {
            has_short_option = true;
        }
        total_premium += std::abs(leg.price * leg.quantity);
    }
    
    // For debit spreads: margin = premium paid
    // For credit spreads: margin = max loss (width - credit) + SPAN
    
    if (trade.spread_type == SpreadType::DEBIT_SPREAD || 
        trade.spread_type == SpreadType::LONG_STRADDLE) {
        // Premium is the margin
        estimate.premium_margin = total_premium * trade.lot_size * lots;
        estimate.span_margin = 0;
        estimate.exposure_margin = 0;
    } else {
        // Credit spread or naked - estimate SPAN
        // This is a rough estimate - actual SPAN should come from broker
        double max_loss = trade.calculate_max_loss_per_lot();
        estimate.span_margin = max_loss * trade.lot_size * lots * 1.2;  // 20% buffer
        estimate.exposure_margin = estimate.span_margin * 0.1;  // 10% exposure
        estimate.premium_margin = 0;
    }
    
    estimate.total_margin = estimate.span_margin + 
                            estimate.exposure_margin + 
                            estimate.premium_margin;
    
    return estimate;
}

bool PositionSizer::check_margin_available(double required_margin,
                                            double available_margin) const {
    return available_margin >= required_margin;
}

// =============================================================================
// Constraint Checking
// =============================================================================

bool PositionSizer::can_open_position(const MarketContext& context) const {
    // Check position count
    if (context.open_positions >= config_.max_open_positions) {
        return false;
    }
    
    // Check daily trade count
    if (context.trades_today >= config_.max_trades_per_day) {
        return false;
    }
    
    // Check daily loss limit
    double daily_loss_limit = config_.total_capital * config_.max_daily_loss;
    if (context.realized_pnl_today < -daily_loss_limit) {
        return false;
    }
    
    return true;
}

PositionSizer::Constraints PositionSizer::get_current_constraints(
    const MarketContext& context) const {
    
    Constraints constraints;
    
    // Calculate remaining capacity
    constraints.remaining_positions = std::max(0, 
        config_.max_open_positions - context.open_positions);
    constraints.remaining_trades_today = std::max(0,
        config_.max_trades_per_day - context.trades_today);
    
    // Calculate remaining risk budget
    double daily_loss_limit = config_.total_capital * config_.max_daily_loss;
    constraints.remaining_risk_budget = daily_loss_limit + context.realized_pnl_today;
    
    // Remaining margin
    constraints.remaining_margin = context.available_margin;
    
    // Max lots
    constraints.max_lots = config_.max_lots;
    
    // Check if trading allowed
    if (constraints.remaining_positions <= 0) {
        constraints.trading_allowed = false;
        constraints.block_reason = "Max positions reached";
    } else if (constraints.remaining_trades_today <= 0) {
        constraints.trading_allowed = false;
        constraints.block_reason = "Max daily trades reached";
    } else if (constraints.remaining_risk_budget <= 0) {
        constraints.trading_allowed = false;
        constraints.block_reason = "Daily loss limit reached";
    } else if (constraints.remaining_margin <= 0) {
        constraints.trading_allowed = false;
        constraints.block_reason = "Insufficient margin";
    } else {
        constraints.trading_allowed = true;
    }
    
    return constraints;
}

// =============================================================================
// Configuration
// =============================================================================

void PositionSizer::update_config(const PositionSizerConfig& config) {
    std::lock_guard lock(mutex_);
    config_ = config;
    LOG_INFO("PositionSizer config updated: capital={}, risk={:.2f}%",
             config_.total_capital, config_.max_risk_per_trade * 100);
}

// =============================================================================
// Factory Function
// =============================================================================

std::unique_ptr<PositionSizer> create_position_sizer(const std::string& config_path) {
    PositionSizerConfig config;
    
    // Load from trading_config.yaml
    std::string path = config_path.empty() ? "config/trading_config.yaml" : config_path;
    
    if (std::filesystem::exists(path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(path);
            
            // Capital settings
            if (yaml["capital"]) {
                auto cap = yaml["capital"];
                if (cap["total_capital"]) 
                    config.total_capital = cap["total_capital"].as<double>();
            }
            
            // Risk parameters
            if (yaml["risk_parameters"]) {
                auto risk = yaml["risk_parameters"];
                if (risk["max_risk_per_trade"]) 
                    config.max_risk_per_trade = risk["max_risk_per_trade"].as<double>();
                if (risk["max_daily_loss"]) 
                    config.max_daily_loss = risk["max_daily_loss"].as<double>();
                if (risk["max_margin_usage"]) 
                    config.max_margin_usage = risk["max_margin_usage"].as<double>();
            }
            
            // Position limits
            if (yaml["position_limits"]) {
                auto limits = yaml["position_limits"];
                if (limits["max_open_positions"]) 
                    config.max_open_positions = limits["max_open_positions"].as<int>();
                if (limits["max_trades_per_day"]) 
                    config.max_trades_per_day = limits["max_trades_per_day"].as<int>();
                if (limits["pyramiding_allowed"]) 
                    config.pyramiding_allowed = limits["pyramiding_allowed"].as<bool>();
                if (limits["averaging_down_allowed"]) 
                    config.averaging_allowed = limits["averaging_down_allowed"].as<bool>();
            }
            
            // Slippage
            if (yaml["slippage"]) {
                auto slip = yaml["slippage"];
                if (slip["expected_slippage_percent"]) 
                    config.expected_slippage_pct = slip["expected_slippage_percent"].as<double>();
            }
            
            LOG_INFO("Loaded position sizer config from: {}", path);
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load position sizer config: {}", e.what());
        }
    }
    
    return std::make_unique<PositionSizer>(config);
}

} // namespace mft::position

