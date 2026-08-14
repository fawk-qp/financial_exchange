#include "portfolio_optimizer.h"
#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <random>
#include <limits>

namespace quant {

PortfolioOptimizer::PortfolioOptimizer(double risk_free_rate, double max_allocation)
    : risk_free_rate_(risk_free_rate), max_allocation_(max_allocation) {}

void PortfolioOptimizer::add_asset(const std::string& ticker, const std::string& name,
                                  const std::vector<double>& returns, double current_price) {
    if (returns.empty()) {
        throw std::invalid_argument("Returns vector cannot be empty");
    }
    
    AssetData asset;
    asset.ticker = ticker;
    asset.name = name;
    asset.returns = returns;
    asset.current_price = current_price;
    
    // Calculate expected return (mean)
    asset.expected_return = std::accumulate(returns.begin(), returns.end(), 0.0) / returns.size();
    
    // Calculate volatility (standard deviation)
    double mean = asset.expected_return;
    double variance = 0.0;
    for (double ret : returns) {
        variance += (ret - mean) * (ret - mean);
    }
    asset.volatility = std::sqrt(variance / returns.size());
    
    assets_.push_back(asset);
}

void PortfolioOptimizer::set_max_allocation(double max_alloc) {
    if (max_alloc <= 0.0 || max_alloc > 1.0) {
        throw std::invalid_argument("Max allocation must be between 0 and 1");
    }
    max_allocation_ = max_alloc;
}

void PortfolioOptimizer::set_sector_limits(const std::map<std::string, double>& sector_limits) {
    sector_limits_ = sector_limits;
}

std::vector<std::vector<double>> PortfolioOptimizer::calculate_covariance_matrix() {
    size_t n = assets_.size();
    std::vector<std::vector<double>> cov_matrix(n, std::vector<double>(n, 0.0));
    
    for (size_t i = 0; i < n; ++i) {
        for (size_t j = 0; j < n; ++j) {
            if (i == j) {
                cov_matrix[i][j] = assets_[i].volatility * assets_[i].volatility;
            } else {
                // Calculate covariance
                const auto& returns_i = assets_[i].returns;
                const auto& returns_j = assets_[j].returns;
                
                double mean_i = assets_[i].expected_return;
                double mean_j = assets_[j].expected_return;
                
                double covariance = 0.0;
                size_t min_len = std::min(returns_i.size(), returns_j.size());
                
                for (size_t k = 0; k < min_len; ++k) {
                    covariance += (returns_i[k] - mean_i) * (returns_j[k] - mean_j);
                }
                covariance /= min_len;
                
                cov_matrix[i][j] = covariance;
            }
        }
    }
    
    return cov_matrix;
}

std::vector<double> PortfolioOptimizer::calculate_expected_returns() {
    std::vector<double> returns;
    for (const auto& asset : assets_) {
        returns.push_back(asset.expected_return);
    }
    return returns;
}

std::vector<double> PortfolioOptimizer::calculate_volatilities() {
    std::vector<double> volatilities;
    for (const auto& asset : assets_) {
        volatilities.push_back(asset.volatility);
    }
    return volatilities;
}

double PortfolioOptimizer::calculate_portfolio_return(const std::vector<double>& weights) {
    double portfolio_return = 0.0;
    auto expected_returns = calculate_expected_returns();
    
    for (size_t i = 0; i < weights.size(); ++i) {
        portfolio_return += weights[i] * expected_returns[i];
    }
    
    return portfolio_return;
}

double PortfolioOptimizer::calculate_portfolio_volatility(const std::vector<double>& weights) {
    auto cov_matrix = calculate_covariance_matrix();
    double portfolio_variance = 0.0;
    
    for (size_t i = 0; i < weights.size(); ++i) {
        for (size_t j = 0; j < weights.size(); ++j) {
            portfolio_variance += weights[i] * weights[j] * cov_matrix[i][j];
        }
    }
    
    return std::sqrt(portfolio_variance);
}

double PortfolioOptimizer::calculate_sharpe_ratio(double portfolio_return, double portfolio_volatility) {
    if (portfolio_volatility == 0.0) return 0.0;
    return (portfolio_return - risk_free_rate_) / portfolio_volatility;
}

bool PortfolioOptimizer::validate_allocation(const std::vector<double>& weights) {
    // Check sum of weights is approximately 1.0
    double sum = std::accumulate(weights.begin(), weights.end(), 0.0);
    if (std::abs(sum - 1.0) > 0.01) return false;
    
    // Check no single asset exceeds max allocation
    for (double weight : weights) {
        if (weight > max_allocation_ + 0.01) return false;
        if (weight < -0.01) return false; // No short selling
    }
    
    return true;
}

std::vector<double> PortfolioOptimizer::solve_markowitz_optimization() {
    if (assets_.empty()) {
        return {};
    }
    
    size_t n = assets_.size();
    std::vector<double> optimal_weights(n, 1.0 / n); // Start with equal weights
    
    // Simulated annealing for portfolio optimization
    std::random_device rd;
    std::mt19937 gen(rd());
    std::uniform_real_distribution<> dis(-0.1, 0.1);
    
    double best_sharpe = -std::numeric_limits<double>::infinity();
    std::vector<double> best_weights = optimal_weights;
    
    double temperature = 1.0;
    double cooling_rate = 0.995;
    int iterations = 10000;
    
    for (int iter = 0; iter < iterations; ++iter) {
        // Generate neighbor solution
        std::vector<double> new_weights = optimal_weights;
        
        // Apply random perturbation
        for (size_t i = 0; i < n; ++i) {
            new_weights[i] += dis(gen);
            new_weights[i] = std::max(0.0, std::min(max_allocation_, new_weights[i]));
        }
        
        // Normalize weights
        double sum = std::accumulate(new_weights.begin(), new_weights.end(), 0.0);
        if (sum > 0) {
            for (auto& weight : new_weights) {
                weight /= sum;
            }
        }
        
        // Calculate metrics
        double portfolio_return = calculate_portfolio_return(new_weights);
        double portfolio_vol = calculate_portfolio_volatility(new_weights);
        double sharpe = calculate_sharpe_ratio(portfolio_return, portfolio_vol);
        
        // Accept if better or with probability based on temperature
        if (sharpe > best_sharpe || (std::exp((sharpe - best_sharpe) / temperature) > 
                                    std::uniform_real_distribution<>(0, 1)(gen))) {
            if (validate_allocation(new_weights)) {
                optimal_weights = new_weights;
                if (sharpe > best_sharpe) {
                    best_sharpe = sharpe;
                    best_weights = new_weights;
                }
            }
        }
        
        temperature *= cooling_rate;
    }
    
    return best_weights;
}

OptimizationResult PortfolioOptimizer::optimize_portfolio() {
    OptimizationResult result;
    
    if (assets_.empty()) {
        result.success = false;
        result.error_message = "No assets added for optimization";
        return result;
    }
    
    try {
        auto optimal_weights = solve_markowitz_optimization();
        
        if (optimal_weights.empty()) {
            result.success = false;
            result.error_message = "Optimization failed to find valid weights";
            return result;
        }
        
        double portfolio_return = calculate_portfolio_return(optimal_weights);
        double portfolio_vol = calculate_portfolio_volatility(optimal_weights);
        double sharpe = calculate_sharpe_ratio(portfolio_return, portfolio_vol);
        
        result.optimal_portfolio.expected_return = portfolio_return;
        result.optimal_portfolio.volatility = portfolio_vol;
        result.optimal_portfolio.sharpe_ratio = sharpe;
        result.optimal_portfolio.max_allocation_limit = max_allocation_;
        
        // Set weights
        for (size_t i = 0; i < optimal_weights.size(); ++i) {
            result.optimal_portfolio.weights[assets_[i].ticker] = optimal_weights[i];
        }
        
        // Generate recommendations
        for (size_t i = 0; i < optimal_weights.size(); ++i) {
            if (optimal_weights[i] > 0.01) { // Only meaningful allocations
                std::string rec = assets_[i].ticker + ": " + 
                                 std::to_string(optimal_weights[i] * 100) + "% allocation";
                result.recommendations.push_back(rec);
            }
        }
        
        result.success = true;
        
    } catch (const std::exception& e) {
        result.success = false;
        result.error_message = std::string("Optimization error: ") + e.what();
    }
    
    return result;
}

OptimizationResult PortfolioOptimizer::optimize_for_target_return(double target_return) {
    // Simplified implementation - could be enhanced with constraint optimization
    auto result = optimize_portfolio();
    
    if (result.success) {
        // Adjust weights to match target return (simplified approach)
        double current_return = result.optimal_portfolio.expected_return;
        double adjustment_factor = target_return / current_return;
        
        for (auto& [ticker, weight] : result.optimal_portfolio.weights) {
            weight *= adjustment_factor;
            weight = std::min(weight, max_allocation_);
        }
        
        // Renormalize
        double total = std::accumulate(result.optimal_portfolio.weights.begin(), 
                                     result.optimal_portfolio.weights.end(), 0.0,
                                     [](double sum, const auto& pair) { return sum + pair.second; });
        
        for (auto& [ticker, weight] : result.optimal_portfolio.weights) {
            weight /= total;
        }
        
        result.optimal_portfolio.expected_return = calculate_portfolio_return(
            std::vector<double>(result.optimal_portfolio.weights.size(), 0.0)); // Simplified
    }
    
    return result;
}

OptimizationResult PortfolioOptimizer::optimize_for_target_volatility(double target_volatility) {
    // Similar to target return optimization
    auto result = optimize_portfolio();
    
    if (result.success) {
        double current_vol = result.optimal_portfolio.volatility;
        double adjustment_factor = target_volatility / current_vol;
        
        for (auto& [ticker, weight] : result.optimal_portfolio.weights) {
            weight *= adjustment_factor;
            weight = std::min(weight, max_allocation_);
        }
        
        // Renormalize
        double total = std::accumulate(result.optimal_portfolio.weights.begin(), 
                                     result.optimal_portfolio.weights.end(), 0.0,
                                     [](double sum, const auto& pair) { return sum + pair.second; });
        
        for (auto& [ticker, weight] : result.optimal_portfolio.weights) {
            weight /= total;
        }
    }
    
    return result;
}

std::vector<PortfolioMetrics> PortfolioOptimizer::calculate_efficient_frontier(int num_points) {
    std::vector<PortfolioMetrics> frontier;
    
    // Calculate min and max returns
    auto returns = calculate_expected_returns();
    double min_return = *std::min_element(returns.begin(), returns.end());
    double max_return = *std::max_element(returns.begin(), returns.end());
    
    double step = (max_return - min_return) / num_points;
    
    for (int i = 0; i <= num_points; ++i) {
        double target_return = min_return + i * step;
        auto result = optimize_for_target_return(target_return);
        
        if (result.success) {
            frontier.push_back(result.optimal_portfolio);
        }
    }
    
    return frontier;
}

std::string PortfolioOptimizer::determine_risk_profile(const std::map<std::string, int>& answers) {
    int score = 0;
    
    // Simple scoring system
    for (const auto& [question, answer] : answers) {
        score += answer;
    }
    
    if (score <= 3) return "Консервативный";
    if (score <= 6) return "Сбалансированный";
    return "Агрессивный";
}

double PortfolioOptimizer::get_risk_tolerance(const std::string& profile) {
    if (profile == "Консервативный") return 0.15; // 15% max vol
    if (profile == "Сбалансированный") return 0.25; // 25% max vol
    if (profile == "Агрессивный") return 0.35; // 35% max vol
    return 0.20; // Default
}

} // namespace quant