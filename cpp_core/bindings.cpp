#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include "portfolio_optimizer.h"

namespace py = pybind11;

PYBIND11_MODULE(portfolio_core, m) {
    m.doc() = "C++ Core for Portfolio Optimization using Modern Portfolio Theory";
    
    py::class_<quant::AssetData>(m, "AssetData")
        .def(py::init<>())
        .def_readwrite("ticker", &quant::AssetData::ticker)
        .def_readwrite("name", &quant::AssetData::name)
        .def_readwrite("returns", &quant::AssetData::returns)
        .def_readwrite("expected_return", &quant::AssetData::expected_return)
        .def_readwrite("volatility", &quant::AssetData::volatility)
        .def_readwrite("current_price", &quant::AssetData::current_price);
    
    py::class_<quant::PortfolioMetrics>(m, "PortfolioMetrics")
        .def(py::init<>())
        .def_readwrite("expected_return", &quant::PortfolioMetrics::expected_return)
        .def_readwrite("volatility", &quant::PortfolioMetrics::volatility)
        .def_readwrite("sharpe_ratio", &quant::PortfolioMetrics::sharpe_ratio)
        .def_readwrite("weights", &quant::PortfolioMetrics::weights)
        .def_readwrite("max_allocation_limit", &quant::PortfolioMetrics::max_allocation_limit);
    
    py::class_<quant::OptimizationResult>(m, "OptimizationResult")
        .def(py::init<>())
        .def_readwrite("success", &quant::OptimizationResult::success)
        .def_readwrite("error_message", &quant::OptimizationResult::error_message)
        .def_readwrite("optimal_portfolio", &quant::OptimizationResult::optimal_portfolio)
        .def_readwrite("recommendations", &quant::OptimizationResult::recommendations);
    
    py::class_<quant::PortfolioOptimizer>(m, "PortfolioOptimizer")
        .def(py::init<double, double>(), 
             py::arg("risk_free_rate") = 0.02, 
             py::arg("max_allocation") = 0.20)
        .def("add_asset", &quant::PortfolioOptimizer::add_asset,
             "Add an asset to the portfolio",
             py::arg("ticker"), py::arg("name"), py::arg("returns"), py::arg("current_price"))
        .def("optimize_portfolio", &quant::PortfolioOptimizer::optimize_portfolio,
             "Optimize portfolio for maximum Sharpe ratio")
        .def("optimize_for_target_return", &quant::PortfolioOptimizer::optimize_for_target_return,
             "Optimize portfolio for target return",
             py::arg("target_return"))
        .def("optimize_for_target_volatility", &quant::PortfolioOptimizer::optimize_for_target_volatility,
             "Optimize portfolio for target volatility",
             py::arg("target_volatility"))
        .def("set_max_allocation", &quant::PortfolioOptimizer::set_max_allocation,
             "Set maximum allocation per asset",
             py::arg("max_alloc"))
        .def("set_sector_limits", &quant::PortfolioOptimizer::set_sector_limits,
             "Set sector allocation limits",
             py::arg("sector_limits"))
        .def("calculate_covariance_matrix", &quant::PortfolioOptimizer::calculate_covariance_matrix,
             "Calculate covariance matrix")
        .def("calculate_expected_returns", &quant::PortfolioOptimizer::calculate_expected_returns,
             "Calculate expected returns")
        .def("calculate_volatilities", &quant::PortfolioOptimizer::calculate_volatilities,
             "Calculate volatilities")
        .def("calculate_efficient_frontier", &quant::PortfolioOptimizer::calculate_efficient_frontier,
             "Calculate efficient frontier",
             py::arg("num_points") = 20)
        .def_static("determine_risk_profile", &quant::PortfolioOptimizer::determine_risk_profile,
             "Determine risk profile from questionnaire answers",
             py::arg("answers"))
        .def_static("get_risk_tolerance", &quant::PortfolioOptimizer::get_risk_tolerance,
             "Get risk tolerance for given profile",
             py::arg("profile"));
    
    m.attr("__version__") = "1.0.0";
}