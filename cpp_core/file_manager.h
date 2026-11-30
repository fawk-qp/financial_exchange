#ifndef PORTFOLIO_OPTIMIZER_H
#define PORTFOLIO_OPTIMIZER_H

#include <vector>
#include <string>
#include <map>
#include <memory>

namespace quant {
    
struct AssetData {
    std::string ticker;
    std::string name;
    std::vector<double> returns;
    double expected_return;
    double volatility;
    double current_price;
};

struct PortfolioMetrics {
    double expected_return;
    double volatility;
    double sharpe_ratio;
    std::map<std::string, double> weights;
    double max_allocation_limit;
};

struct OptimizationResult {
    bool success;
    std::string error_message;
    PortfolioMetrics optimal_portfolio;
    std::vector<std::string> recommendations;
};

class PortfolioOptimizer {
public:
    PortfolioOptimizer(double risk_free_rate = 0.02, double max_allocation = 0.20);
    
    // Core MPT functions
    void add_asset(const std::string& ticker, const std::string& name, 
                   const std::vector<double>& returns, double current_price);
    
    OptimizationResult optimize_portfolio();
    OptimizationResult optimize_for_target_return(double target_return);
    OptimizationResult optimize_for_target_volatility(double target_volatility);
    
    // Risk management
    void set_max_allocation(double max_alloc);
    void set_sector_limits(const std::map<std::string, double>& sector_limits);
    
    // Analytics
    std::vector<std::vector<double>> calculate_covariance_matrix();
    std::vector<double> calculate_expected_returns();
    std::vector<double> calculate_volatilities();
    
    // Efficient frontier
    std::vector<PortfolioMetrics> calculate_efficient_frontier(int num_points = 20);
    
    // Risk profiling
    static std::string determine_risk_profile(const std::map<std::string, int>& answers);
    static double get_risk_tolerance(const std::string& profile);
    
private:
    std::vector<AssetData> assets_;
    double risk_free_rate_;
    double max_allocation_;
    std::map<std::string, double> sector_limits_;
    
    // Helper functions
    double calculate_portfolio_return(const std::vector<double>& weights);
    double calculate_portfolio_volatility(const std::vector<double>& weights);
    double calculate_sharpe_ratio(double portfolio_return, double portfolio_volatility);
    std::vector<double> solve_markowitz_optimization();
    bool validate_allocation(const std::vector<double>& weights);
};

} // namespace quant

#endif // PORTFOLIO_OPTIMIZER_H