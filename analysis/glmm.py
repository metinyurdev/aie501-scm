from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logsumexp
from scipy.stats import norm

NODES, WEIGHTS = np.polynomial.hermite.hermgauss(25)


@dataclass
class Fit:
    names: list
    beta: np.ndarray
    cov: np.ndarray
    sigma: float
    loglik: float

    def table(self):
        se = np.sqrt(np.diag(self.cov))
        z = self.beta / se
        return pd.DataFrame({
            "terim": self.names, "beta": self.beta, "se": se,
            "or": np.exp(self.beta),
            "or_alt": np.exp(self.beta - 1.96 * se), "or_ust": np.exp(self.beta + 1.96 * se),
            "p": 2 * norm.sf(abs(z)),
        })

    @property
    def icc(self):
        return self.sigma**2 / (self.sigma**2 + np.pi**2 / 3)

    @property
    def aic(self):
        return 2 * (len(self.beta) + 1) - 2 * self.loglik

    def predict(self, X):
        u = np.sqrt(2) * self.sigma * NODES
        eta = np.asarray(X, float) @ self.beta
        return expit(eta[:, None] + u) @ (WEIGHTS / np.sqrt(np.pi))


def group_terms(eta, y, X, sigma):
    u = 0.0
    for _ in range(50):
        p = expit(eta + u)
        step = (np.sum(y - p) - u / sigma**2) / (np.sum(p * (1 - p)) + 1 / sigma**2)
        u += step
        if abs(step) < 1e-10:
            break
    p = expit(eta + u)
    scale = np.sqrt(2 / (np.sum(p * (1 - p)) + 1 / sigma**2))
    nodes = u + scale * NODES
    full = eta[:, None] + nodes
    log_f = (y[:, None] * full - np.logaddexp(0, full)).sum(0) + norm.logpdf(nodes, scale=sigma)
    log_w = log_f + NODES**2 + np.log(WEIGHTS * scale)
    total = logsumexp(log_w)
    post = np.exp(log_w - total)
    grad = X.T @ (y - expit(full) @ post)
    return total, grad, post @ (nodes**2 / sigma**2 - 1)


def fit(X, y, groups):
    """Rastgele kesişimli lojistik regresyon (uyarlamalı Gauss-Hermite)."""
    names, X, y = list(X.columns), X.to_numpy(float), np.asarray(y, float)
    index = [np.flatnonzero(groups == g) for g in pd.unique(groups)]
    parts = [(X[i], y[i]) for i in index]

    def objective(theta):
        beta, sigma = theta[:-1], np.exp(theta[-1])
        value, grad = 0.0, np.zeros_like(theta)
        for Xg, yg in parts:
            ll, g_beta, g_sigma = group_terms(Xg @ beta, yg, Xg, sigma)
            value += ll
            grad += np.append(g_beta, g_sigma)
        return -value, -grad

    start = np.zeros(X.shape[1] + 1)
    start[0], start[-1] = np.log(y.mean() / (1 - y.mean())), np.log(0.7)
    res = minimize(objective, start, jac=True, method="BFGS", options={"gtol": 1e-4, "maxiter": 500})
    if np.abs(res.jac).max() > 1e-2:
        raise RuntimeError(f"yakınsamadı: {res.message}")

    h = 1e-4
    hess = np.array([
        (objective(res.x + h * e)[1] - objective(res.x - h * e)[1]) / (2 * h) for e in np.eye(len(res.x))
    ])
    cov = np.linalg.inv((hess + hess.T) / 2)[:-1, :-1]
    return Fit(names, res.x[:-1], cov, float(np.exp(res.x[-1])), -res.fun)
