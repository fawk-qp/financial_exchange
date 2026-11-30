#include "portfolio_optimizer.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <utility>

namespace quant {

PortfolioOptimizer::PortfolioOptimizer(double risk_free_rate, double max_allocation)
    : risk_free_rate_(risk_free_rate), max_allocation_(max_allocation) {
    if (!std::isfinite(risk_free_rate_)) {
        throw std::invalid_argument("Risk-free rate must be finite");
    }
    if (!std::isfinite(max_allocation_) || max_allocation_ <= 0.0 || max_allocation_ > 1.0) {
        throw std::invalid_argument("Max allocation must be between 0 and 1");
    }
}

void PortfolioOptimizer::add_asset(const std::string& ticker, const std::string& name,
                                    const std::vector<double>& returns, double current_price) {
    if (returns.empty()) {
        throw std::invalid_argument("Returns vector cannot be empty");
    }
    if (!std::all_of(returns.begin(), returns.end(), [](double value) {
            return std::isfinite(value);
        })) {
        throw std::invalid_argument("Returns must be finite");
    }
    if (!std::isfinite(current_price) || current_price <= 0.0) {
        throw std::invalid_argument("Current price must be a positive finite number");
    }
    if (!assets_.empty() && returns.size() != assets_.front().returns.size()) {
        throw std::invalid_argument("All assets must have the same number of returns");
    }

    AssetData asset;
    asset.ticker = ticker;
    asset.name = name;
    asset.returns = returns;
    asset.current_price = current_price;
    asset.expected_return = std::accumulate(returns.begin(), returns.end(), 0.0) / returns.size();

    const double mean = asset.expected_return;
    double variance = 0.0;
    for (double ret : returns) {
        variance += (ret - mean) * (ret - mean);
    }
    asset.volatility = std::sqrt(variance / returns.size());

    assets_.push_back(asset);
}

void PortfolioOptimizer::set_max_allocation(double max_alloc) {
    if (!std::isfinite(max_alloc) || max_alloc <= 0.0 || max_alloc > 1.0) {
        throw std::invalid_argument("Max allocation must be between 0 and 1");
    }
    max_allocation_ = max_alloc;
}

void PortfolioOptimizer::set_sector_limits(const std::map<std::string, double>& sector_limits) {
    sector_limits_ = sector_limits;
}

std::vector<std::vector<double>> PortfolioOptimizer::calculate_covariance_matrix() {
    const size_t n = assets_.size();
    std::vector<std::vector<double>> cov_matrix(n, std::vector<double>(n, 0.0));

    for (size_t i = 0; i < n; ++i) {
        for (size_t j = 0; j < n; ++j) {
            if (i == j) {
                cov_matrix[i][j] = assets_[i].volatility * assets_[i].volatility;
            } else {
                const auto& returns_i = assets_[i].returns;
                const auto& returns_j = assets_[j].returns;

                const double mean_i = assets_[i].expected_return;
                const double mean_j = assets_[j].expected_return;
                double covariance = 0.0;
                const size_t min_len = std::min(returns_i.size(), returns_j.size());

                if (min_len == 0) {
                    cov_matrix[i][j] = 0.0;
                    continue;
                }

                for (size_t k = 0; k < min_len; ++k) {
                    covariance += (returns_i[k] - mean_i) * (returns_j[k] - mean_j);
                }
                covariance /= static_cast<double>(min_len);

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
    if (weights.empty() || assets_.empty()) {
        return 0.0;
    }

    double portfolio_return = 0.0;
    const size_t count = std::min(weights.size(), assets_.size());
    for (size_t i = 0; i < count; ++i) {
        portfolio_return += weights[i] * assets_[i].expected_return;
    }
    return portfolio_return;
}

double PortfolioOptimizer::calculate_portfolio_volatility(const std::vector<double>& weights) {
    if (weights.empty() || assets_.empty()) {
        return 0.0;
    }

    auto cov_matrix = calculate_covariance_matrix();
    const size_t count = std::min(weights.size(), assets_.size());
    double portfolio_variance = 0.0;

    for (size_t i = 0; i < count; ++i) {
        for (size_t j = 0; j < count; ++j) {
            portfolio_variance += weights[i] * weights[j] * cov_matrix[i][j];
        }
    }

    return std::sqrt(portfolio_variance);
}

double PortfolioOptimizer::calculate_sharpe_ratio(double portfolio_return, double portfolio_volatility) {
    if (portfolio_volatility == 0.0) {
        return 0.0;
    }

    return (portfolio_return - risk_free_rate_) / portfolio_volatility;
}

bool PortfolioOptimizer::validate_allocation(const std::vector<double>& weights) {
    double sum = std::accumulate(weights.begin(), weights.end(), 0.0);
    if (std::abs(sum - 1.0) > 0.01) {
        return false;
    }

    for (double weight : weights) {
        if (weight > max_allocation_ + 0.01 || weight < -0.01) {
            return false;
        }
    }

    return true;
}

std::vector<double> PortfolioOptimizer::solve_markowitz_optimization() {
    if (assets_.empty()) {
        return {};
    }

    const size_t n = assets_.size();
    std::vector<double> optimal_weights(n, 1.0 / static_cast<double>(n));

    std::random_device rd;
    std::mt19937 gen(rd());
    std::uniform_real_distribution<double> dis(-0.1, 0.1);

    double best_sharpe = -std::numeric_limits<double>::infinity();
    std::vector<double> best_weights = optimal_weights;

    double temperature = 1.0;
    const double cooling_rate = 0.995;
    const int iterations = 10000;

    for (int iter = 0; iter < iterations; ++iter) {
        std::vector<double> new_weights = optimal_weights;
        for (size_t i = 0; i < n; ++i) {
            new_weights[i] += dis(gen);
            new_weights[i] = std::max(0.0, std::min(max_allocation_, new_weights[i]));
        }

        double sum = std::accumulate(new_weights.begin(), new_weights.end(), 0.0);
        if (sum > 0.0) {
            for (auto& weight : new_weights) {
                weight /= sum;
            }
        }

        double portfolio_return = calculate_portfolio_return(new_weights);
        double portfolio_volatility = calculate_portfolio_volatility(new_weights);
        double sharpe = calculate_sharpe_ratio(portfolio_return, portfolio_volatility);

        double acceptance_probability = 0.0;
        if (sharpe > best_sharpe) {
            acceptance_probability = 1.0;
        } else if (temperature > 0.0) {
            acceptance_probability = std::exp((sharpe - best_sharpe) / temperature);
        }

        if (acceptance_probability > 0.0 &&
            std::uniform_real_distribution<double>(0.0, 1.0)(gen) < acceptance_probability) {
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

    if (assets_.size() * max_allocation_ < 1.0 - 1e-12) {
        result.success = false;
        result.error_message = "Max allocation is too low for the number of assets";
        return result;
    }

    try {
        auto optimal_weights = solve_markowitz_optimization();

        if (optimal_weights.empty()) {
            result.success = false;
            result.error_message = "Optimization failed to find valid weights";
            return result;
        }

        const double portfolio_return = calculate_portfolio_return(optimal_weights);
        const double portfolio_volatility = calculate_portfolio_volatility(optimal_weights);
        const double sharpe = calculate_sharpe_ratio(portfolio_return, portfolio_volatility);

        result.optimal_portfolio.expected_return = portfolio_return;
        result.optimal_portfolio.volatility = portfolio_volatility;
        result.optimal_portfolio.sharpe_ratio = sharpe;
        result.optimal_portfolio.max_allocation_limit = max_allocation_;

        for (size_t i = 0; i < optimal_weights.size(); ++i) {
            result.optimal_portfolio.weights[assets_[i].ticker] = optimal_weights[i];
        }

        for (size_t i = 0; i < optimal_weights.size(); ++i) {
            if (optimal_weights[i] > 0.01) {
                result.recommendations.push_back(
                    assets_[i].ticker + ": " +
                    std::to_string(optimal_weights[i] * 100) + "% allocation");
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
    if (!std::isfinite(target_return)) {
        OptimizationResult result;
        result.success = false;
        result.error_message = "Target return must be finite";
        return result;
    }

    auto result = optimize_portfolio();
    if (!result.success || assets_.empty()) {
        return result;
    }

    std::vector<double> weights(assets_.size(), 0.0);
    for (size_t i = 0; i < assets_.size(); ++i) {
        const auto it = result.optimal_portfolio.weights.find(assets_[i].ticker);
        if (it != result.optimal_portfolio.weights.end()) {
            weights[i] = it->second;
        }
    }

    const double current_return = calculate_portfolio_return(weights);
    auto make_extreme_weights = [this](bool maximize) {
        std::vector<size_t> order(assets_.size());
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(), [this, maximize](size_t left, size_t right) {
            return maximize
                ? assets_[left].expected_return > assets_[right].expected_return
                : assets_[left].expected_return < assets_[right].expected_return;
        });

        std::vector<double> extreme_weights(assets_.size(), 0.0);
        double remaining = 1.0;
        for (size_t index : order) {
            extreme_weights[index] = std::min(max_allocation_, remaining);
            remaining -= extreme_weights[index];
            if (remaining <= 1e-12) {
                break;
            }
        }
        return extreme_weights;
    };

    const auto min_weights = make_extreme_weights(false);
    const auto max_weights = make_extreme_weights(true);
    const double min_return = calculate_portfolio_return(min_weights);
    const double max_return = calculate_portfolio_return(max_weights);
    if (target_return < min_return - 1e-12 || target_return > max_return + 1e-12) {
        result.success = false;
        result.error_message = "Target return is outside the feasible range";
        return result;
    }

    if (std::abs(target_return - current_return) > 1e-12) {
        const auto& endpoint_weights = target_return > current_return ? max_weights : min_weights;
        const double endpoint_return = target_return > current_return ? max_return : min_return;
        if (std::abs(endpoint_return - current_return) <= 1e-12) {
            result.success = false;
            result.error_message = "Target return cannot be reached";
            return result;
        }

        const double factor = (target_return - current_return) /
                              (endpoint_return - current_return);
        for (size_t i = 0; i < weights.size(); ++i) {
            weights[i] += factor * (endpoint_weights[i] - weights[i]);
        }
    }

    result.optimal_portfolio.weights.clear();
    for (size_t i = 0; i < assets_.size(); ++i) {
        result.optimal_portfolio.weights[assets_[i].ticker] = weights[i];
    }

    result.optimal_portfolio.expected_return = calculate_portfolio_return(weights);
    result.optimal_portfolio.volatility = calculate_portfolio_volatility(weights);
    result.optimal_portfolio.sharpe_ratio = calculate_sharpe_ratio(
        result.optimal_portfolio.expected_return, result.optimal_portfolio.volatility);
    result.optimal_portfolio.max_allocation_limit = max_allocation_;

    result.recommendations.clear();
    for (size_t i = 0; i < weights.size(); ++i) {
        if (weights[i] > 0.01) {
            result.recommendations.push_back(
                assets_[i].ticker + ": " +
                std::to_string(weights[i] * 100) + "% allocation");
        }
    }

    return result;
}

OptimizationResult PortfolioOptimizer::optimize_for_target_volatility(double target_volatility) {
    if (!std::isfinite(target_volatility)) {
        OptimizationResult result;
        result.success = false;
        result.error_message = "Target volatility must be finite";
        return result;
    }

    auto result = optimize_portfolio();
    if (!result.success || assets_.empty()) {
        return result;
    }

    std::vector<double> weights(assets_.size(), 0.0);
    for (size_t i = 0; i < assets_.size(); ++i) {
        const auto it = result.optimal_portfolio.weights.find(assets_[i].ticker);
        if (it != result.optimal_portfolio.weights.end()) {
            weights[i] = it->second;
        }
    }

    const auto covariance_matrix = calculate_covariance_matrix();
    const auto portfolio_volatility = [&covariance_matrix](const std::vector<double>& values) {
        double variance = 0.0;
        for (size_t i = 0; i < values.size(); ++i) {
            for (size_t j = 0; j < values.size(); ++j) {
                variance += values[i] * values[j] * covariance_matrix[i][j];
            }
        }
        return std::sqrt(variance);
    };

    const double current_volatility = portfolio_volatility(weights);
    if (target_volatility < 0.0) {
        result.success = false;
        result.error_message = "Target volatility cannot be negative";
        return result;
    }
    if (std::abs(current_volatility) < std::numeric_limits<double>::epsilon()) {
        if (target_volatility > std::numeric_limits<double>::epsilon()) {
            result.success = false;
            result.error_message = "Target volatility cannot be reached";
        }
        return result;
    }

    if (std::abs(current_volatility - target_volatility) <= 1e-8) {
        return result;
    }

    std::vector<std::vector<double>> candidates;
    candidates.emplace_back(assets_.size(), 1.0 / static_cast<double>(assets_.size()));
    if (assets_.size() > 1) {
        for (size_t i = 0; i < assets_.size(); ++i) {
            std::vector<double> candidate(
                assets_.size(),
                (1.0 - max_allocation_) / static_cast<double>(assets_.size() - 1));
            candidate[i] = max_allocation_;
            candidates.push_back(std::move(candidate));
        }
    }

    std::vector<double> adjusted_weights;
    bool found_target = false;
    for (const auto& endpoint : candidates) {
        double previous_alpha = 0.0;
        double previous_difference = current_volatility - target_volatility;
        for (int step = 1; step <= 100; ++step) {
            const double alpha = step / 100.0;
            std::vector<double> candidate(weights.size());
            for (size_t i = 0; i < weights.size(); ++i) {
                candidate[i] = weights[i] + alpha * (endpoint[i] - weights[i]);
            }

            const double difference = portfolio_volatility(candidate) - target_volatility;
            if (previous_difference * difference <= 0.0) {
                double low = previous_alpha;
                double high = alpha;
                double low_difference = previous_difference;
                for (int iteration = 0; iteration < 50; ++iteration) {
                    const double middle = (low + high) / 2.0;
                    std::vector<double> middle_weights(weights.size());
                    for (size_t i = 0; i < weights.size(); ++i) {
                        middle_weights[i] =
                            weights[i] + middle * (endpoint[i] - weights[i]);
                    }

                    const double middle_difference =
                        portfolio_volatility(middle_weights) - target_volatility;
                    if (low_difference * middle_difference <= 0.0) {
                        high = middle;
                    } else {
                        low = middle;
                        low_difference = middle_difference;
                    }
                }

                const double factor = (low + high) / 2.0;
                adjusted_weights.resize(weights.size());
                for (size_t i = 0; i < weights.size(); ++i) {
                    adjusted_weights[i] = weights[i] + factor * (endpoint[i] - weights[i]);
                }
                found_target = true;
                break;
            }

            previous_alpha = alpha;
            previous_difference = difference;
        }
        if (found_target) {
            break;
        }
    }

    if (!found_target) {
        result.success = false;
        result.error_message = "Target volatility is outside the searched feasible range";
        return result;
    }

    weights = std::move(adjusted_weights);
    result.optimal_portfolio.weights.clear();
    for (size_t i = 0; i < assets_.size(); ++i) {
        result.optimal_portfolio.weights[assets_[i].ticker] = weights[i];
    }

    result.optimal_portfolio.expected_return = calculate_portfolio_return(weights);
    result.optimal_portfolio.volatility = calculate_portfolio_volatility(weights);
    result.optimal_portfolio.sharpe_ratio = calculate_sharpe_ratio(
        result.optimal_portfolio.expected_return, result.optimal_portfolio.volatility);
    result.optimal_portfolio.max_allocation_limit = max_allocation_;

    result.recommendations.clear();
    for (size_t i = 0; i < weights.size(); ++i) {
        if (weights[i] > 0.01) {
            result.recommendations.push_back(
                assets_[i].ticker + ": " +
                std::to_string(weights[i] * 100) + "% allocation");
        }
    }

    return result;
}

std::vector<PortfolioMetrics> PortfolioOptimizer::calculate_efficient_frontier(int num_points) {
    std::vector<PortfolioMetrics> frontier;
    if (num_points <= 0 || assets_.empty()) {
        return frontier;
    }

    auto returns = calculate_expected_returns();
    if (returns.empty()) {
        return frontier;
    }

    const double min_return = *std::min_element(returns.begin(), returns.end());
    const double max_return = *std::max_element(returns.begin(), returns.end());

    if (std::abs(max_return - min_return) < std::numeric_limits<double>::epsilon()) {
        auto result = optimize_for_target_return(min_return);
        if (result.success) {
            frontier.push_back(result.optimal_portfolio);
        }
        return frontier;
    }

    const double step = (max_return - min_return) / static_cast<double>(num_points);
    for (int i = 0; i <= num_points; ++i) {
        const double target_return = min_return + i * step;
        auto result = optimize_for_target_return(target_return);
        if (result.success) {
            frontier.push_back(result.optimal_portfolio);
        }
    }

    return frontier;
}

std::string PortfolioOptimizer::determine_risk_profile(const std::map<std::string, int>& answers) {
    int score = 0;
    for (const auto& answer : answers) {
        score += answer.second;
    }

    if (score <= 3) {
        return "Консервативный";
    }
    if (score <= 6) {
        return "Сбалансированный";
    }
    return "Агрессивный";
}

double PortfolioOptimizer::get_risk_tolerance(const std::string& profile) {
    if (profile == "Консервативный") {
        return 0.15;
    }
    if (profile == "Сбалансированный") {
        return 0.25;
    }
    if (profile == "Агрессивный") {
        return 0.35;
    }
    return 0.20;
}

}
