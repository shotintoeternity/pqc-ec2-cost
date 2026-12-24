# Main-study report: cohorts c1, c2, c3, c4, c5 (5), 8 workers, On-Demand prices

## Cost per billion operations (median over cohorts; range in brackets)

| operation | library | c7g | c7a | c7i | cheapest |
|---|---|---|---|---|---|
| mlkem768-decaps | fastpq | $0.112 [0.112–0.112] | $0.057 [0.057–0.069] | $0.082 [0.082–0.086] | c7a |
| mlkem768-decaps | openssl | $0.562 [0.559–0.563] | $0.644 [0.638–0.759] | $1.023 [0.986–1.044] | c7g |
| mlkem768-encaps | fastpq | $0.089 [0.089–0.089] | $0.046 [0.046–0.056] | $0.077 [0.077–0.080] | c7a |
| mlkem768-encaps | openssl | $0.425 [0.424–0.428] | $0.487 [0.482–0.570] | $0.770 [0.764–0.806] | c7g |
| mlkem768-keygen | fastpq | $0.091 [0.091–0.091] | $0.057 [0.056–0.057] | $0.076 [0.076–0.080] | c7a |
| mlkem768-keygen | openssl | $0.393 [0.393–0.394] | $0.417 [0.413–0.520] | $0.689 [0.673–0.725] | c7g |
| mlkem768-decaps-prepared | fastpq | $0.057 [0.057–0.058] | $0.038 [0.038–0.038] | $0.051 [0.049–0.052] | c7a |
| mlkem768-decaps-prepared | openssl | $0.334 [0.333–0.335] | $0.407 [0.407–0.408] | $0.589 [0.584–0.613] | c7g |
| mlkem768-encaps-prepared | fastpq | $0.032 [0.032–0.032] | $0.017 [0.017–0.017] | $0.021 [0.020–0.022] | c7a |
| mlkem768-encaps-prepared | openssl | $0.206 [0.205–0.207] | $0.260 [0.259–0.260] | $0.411 [0.395–0.420] | c7g |
| mlkem768-keygen-decaps | fastpq | $0.148 [0.148–0.148] | $0.096 [0.096–0.096] | $0.128 [0.127–0.135] | c7a |
| mlkem768-keygen-decaps | openssl | $0.717 [0.714–0.719] | $0.819 [0.816–0.979] | $1.272 [1.258–1.328] | c7g |
| mldsa65-keygen | fastpq | $0.349 [0.349–0.349] | $0.188 [0.188–0.189] | $0.265 [0.259–0.295] | c7a |
| mldsa65-keygen | openssl | $2.020 [2.018–2.021] | $2.343 [2.341–2.346] | $3.255 [3.234–3.397] | c7g |
| mldsa65-sign | fastpq | $0.922 [0.922–0.922] | $0.519 [0.518–0.519] | $0.851 [0.840–0.958] | c7a |
| mldsa65-sign | openssl | $12.754 [12.750–12.759] | $14.719 [14.708–17.382] | $18.684 [18.572–19.548] | c7g |
| mldsa65-sign-prepared | fastpq | $0.689 [0.689–0.691] | $0.403 [0.402–0.490] | $0.673 [0.669–0.762] | c7a |
| mldsa65-sign-prepared | openssl | $11.034 [11.032–11.038] | $12.758 [12.752–12.768] | $16.217 [16.032–16.810] | c7g |
| mldsa65-verify | fastpq | $0.368 [0.368–0.368] | $0.210 [0.209–0.233] | $0.299 [0.294–0.335] | c7a |
| mldsa65-verify | openssl | $2.167 [2.165–2.169] | $2.498 [2.497–2.501] | $3.402 [3.282–3.603] | c7g |
| sha3-256-64 | fastpq | $0.003 [0.003–0.003] | $0.004 [0.004–0.004] | $0.006 [0.005–0.006] | c7g |
| sha3-256-64 | openssl | $0.004 [0.004–0.004] | $0.005 [0.005–0.005] | $0.007 [0.007–0.007] | c7g |
| sha3-256-4096 | fastpq | $0.079 [0.079–0.079] | $0.085 [0.085–0.103] | $0.097 [0.094–0.099] | c7g |
| sha3-256-4096 | openssl | $0.100 [0.100–0.100] | $0.119 [0.119–0.155] | $0.180 [0.179–0.188] | c7g |

## Pre-registered ranking rule (A ahead of B: cheaper in ≥4 cohorts and median ratio >3% from 1)

| operation | library | pair | ratios A/B per cohort | median | wins A–B | verdict |
|---|---|---|---|---|---|---|
| mlkem768-decaps | fastpq | c7g/c7a | 1.62 1.95 1.95 1.96 1.96 | 1.948 | 0–5 | **c7a** ahead |
| mlkem768-decaps | fastpq | c7g/c7i | 1.37 1.30 1.37 1.31 1.36 | 1.358 | 0–5 | **c7i** ahead |
| mlkem768-decaps | fastpq | c7a/c7i | 0.85 0.67 0.70 0.67 0.69 | 0.692 | 5–0 | **c7a** ahead |
| mlkem768-decaps | openssl | c7g/c7a | 0.74 0.87 0.88 0.87 0.87 | 0.871 | 5–0 | **c7g** ahead |
| mlkem768-decaps | openssl | c7g/c7i | 0.55 0.54 0.57 0.55 0.57 | 0.548 | 5–0 | **c7g** ahead |
| mlkem768-decaps | openssl | c7a/c7i | 0.74 0.62 0.64 0.63 0.65 | 0.643 | 5–0 | **c7a** ahead |
| mlkem768-encaps | fastpq | c7g/c7a | 1.59 1.94 1.95 1.94 1.94 | 1.942 | 0–5 | **c7a** ahead |
| mlkem768-encaps | fastpq | c7g/c7i | 1.16 1.11 1.16 1.13 1.16 | 1.156 | 0–5 | **c7i** ahead |
| mlkem768-encaps | fastpq | c7a/c7i | 0.73 0.57 0.60 0.58 0.60 | 0.595 | 5–0 | **c7a** ahead |
| mlkem768-encaps | openssl | c7g/c7a | 0.74 0.87 0.89 0.88 0.88 | 0.876 | 5–0 | **c7g** ahead |
| mlkem768-encaps | openssl | c7g/c7i | 0.55 0.53 0.56 0.54 0.55 | 0.554 | 5–0 | **c7g** ahead |
| mlkem768-encaps | openssl | c7a/c7i | 0.75 0.60 0.63 0.62 0.63 | 0.631 | 5–0 | **c7a** ahead |
| mlkem768-keygen | fastpq | c7g/c7a | 1.61 1.60 1.61 1.60 1.60 | 1.604 | 0–5 | **c7a** ahead |
| mlkem768-keygen | fastpq | c7g/c7i | 1.20 1.13 1.19 1.15 1.19 | 1.189 | 0–5 | **c7i** ahead |
| mlkem768-keygen | fastpq | c7a/c7i | 0.74 0.70 0.74 0.72 0.74 | 0.739 | 5–0 | **c7a** ahead |
| mlkem768-keygen | openssl | c7g/c7a | 0.75 0.94 0.95 0.95 0.94 | 0.944 | 5–0 | **c7g** ahead |
| mlkem768-keygen | openssl | c7g/c7i | 0.54 0.56 0.58 0.57 0.58 | 0.572 | 5–0 | **c7g** ahead |
| mlkem768-keygen | openssl | c7a/c7i | 0.72 0.59 0.61 0.60 0.62 | 0.613 | 5–0 | **c7a** ahead |
| mlkem768-decaps-prepared | fastpq | c7g/c7a | 1.51 1.49 1.49 1.50 1.49 | 1.494 | 0–5 | **c7a** ahead |
| mlkem768-decaps-prepared | fastpq | c7g/c7i | 1.12 1.11 1.17 1.14 1.18 | 1.138 | 0–5 | **c7i** ahead |
| mlkem768-decaps-prepared | fastpq | c7a/c7i | 0.74 0.75 0.79 0.76 0.79 | 0.761 | 5–0 | **c7a** ahead |
| mlkem768-decaps-prepared | openssl | c7g/c7a | 0.82 0.82 0.82 0.82 0.82 | 0.820 | 5–0 | **c7g** ahead |
| mlkem768-decaps-prepared | openssl | c7g/c7i | 0.57 0.54 0.57 0.55 0.57 | 0.568 | 5–0 | **c7g** ahead |
| mlkem768-decaps-prepared | openssl | c7a/c7i | 0.70 0.66 0.69 0.67 0.69 | 0.691 | 5–0 | **c7a** ahead |
| mlkem768-encaps-prepared | fastpq | c7g/c7a | 1.89 1.89 1.90 1.90 1.90 | 1.896 | 0–5 | **c7a** ahead |
| mlkem768-encaps-prepared | fastpq | c7g/c7i | 1.55 1.45 1.53 1.48 1.55 | 1.531 | 0–5 | **c7i** ahead |
| mlkem768-encaps-prepared | fastpq | c7a/c7i | 0.82 0.76 0.81 0.78 0.82 | 0.805 | 5–0 | **c7a** ahead |
| mlkem768-encaps-prepared | openssl | c7g/c7a | 0.79 0.79 0.79 0.80 0.80 | 0.792 | 5–0 | **c7g** ahead |
| mlkem768-encaps-prepared | openssl | c7g/c7i | 0.49 0.50 0.51 0.50 0.52 | 0.504 | 5–0 | **c7g** ahead |
| mlkem768-encaps-prepared | openssl | c7a/c7i | 0.62 0.63 0.65 0.63 0.66 | 0.632 | 5–0 | **c7a** ahead |
| mlkem768-keygen-decaps | fastpq | c7g/c7a | 1.54 1.54 1.54 1.54 1.54 | 1.541 | 0–5 | **c7a** ahead |
| mlkem768-keygen-decaps | fastpq | c7g/c7i | 1.17 1.10 1.16 1.12 1.16 | 1.155 | 0–5 | **c7i** ahead |
| mlkem768-keygen-decaps | fastpq | c7a/c7i | 0.76 0.71 0.75 0.73 0.75 | 0.749 | 5–0 | **c7a** ahead |
| mlkem768-keygen-decaps | openssl | c7g/c7a | 0.73 0.87 0.88 0.87 0.88 | 0.873 | 5–0 | **c7g** ahead |
| mlkem768-keygen-decaps | openssl | c7g/c7i | 0.57 0.54 0.56 0.55 0.57 | 0.565 | 5–0 | **c7g** ahead |
| mlkem768-keygen-decaps | openssl | c7a/c7i | 0.78 0.62 0.64 0.63 0.65 | 0.641 | 5–0 | **c7a** ahead |
| mldsa65-keygen | fastpq | c7g/c7a | 1.85 1.85 1.86 1.85 1.85 | 1.851 | 0–5 | **c7a** ahead |
| mldsa65-keygen | fastpq | c7g/c7i | 1.32 1.18 1.34 1.20 1.34 | 1.318 | 0–5 | **c7i** ahead |
| mldsa65-keygen | fastpq | c7a/c7i | 0.71 0.64 0.72 0.65 0.73 | 0.712 | 5–0 | **c7a** ahead |
| mldsa65-keygen | openssl | c7g/c7a | 0.86 0.86 0.86 0.86 0.86 | 0.862 | 5–0 | **c7g** ahead |
| mldsa65-keygen | openssl | c7g/c7i | 0.62 0.59 0.62 0.60 0.62 | 0.621 | 5–0 | **c7g** ahead |
| mldsa65-keygen | openssl | c7a/c7i | 0.72 0.69 0.72 0.70 0.72 | 0.719 | 5–0 | **c7a** ahead |
| mldsa65-sign | fastpq | c7g/c7a | 1.78 1.78 1.78 1.78 1.78 | 1.778 | 0–5 | **c7a** ahead |
| mldsa65-sign | fastpq | c7g/c7i | 1.10 0.96 1.09 0.97 1.08 | 1.084 | 2–3 | inconclusive |
| mldsa65-sign | fastpq | c7a/c7i | 0.62 0.54 0.61 0.55 0.61 | 0.609 | 5–0 | **c7a** ahead |
| mldsa65-sign | openssl | c7g/c7a | 0.73 0.87 0.87 0.87 0.87 | 0.866 | 5–0 | **c7g** ahead |
| mldsa65-sign | openssl | c7g/c7i | 0.69 0.65 0.68 0.66 0.68 | 0.683 | 5–0 | **c7g** ahead |
| mldsa65-sign | openssl | c7a/c7i | 0.94 0.75 0.79 0.76 0.79 | 0.788 | 5–0 | **c7a** ahead |
| mldsa65-sign-prepared | fastpq | c7g/c7a | 1.41 1.70 1.71 1.71 1.71 | 1.712 | 0–5 | **c7a** ahead |
| mldsa65-sign-prepared | fastpq | c7g/c7i | 1.03 0.90 1.02 0.91 1.03 | 1.024 | 2–3 | inconclusive |
| mldsa65-sign-prepared | fastpq | c7a/c7i | 0.73 0.53 0.60 0.53 0.60 | 0.598 | 5–0 | **c7a** ahead |
| mldsa65-sign-prepared | openssl | c7g/c7a | 0.86 0.86 0.87 0.86 0.87 | 0.865 | 5–0 | **c7g** ahead |
| mldsa65-sign-prepared | openssl | c7g/c7i | 0.68 0.66 0.69 0.67 0.69 | 0.681 | 5–0 | **c7g** ahead |
| mldsa65-sign-prepared | openssl | c7a/c7i | 0.79 0.76 0.79 0.77 0.80 | 0.787 | 5–0 | **c7a** ahead |
| mldsa65-verify | fastpq | c7g/c7a | 1.58 1.75 1.76 1.75 1.75 | 1.752 | 0–5 | **c7a** ahead |
| mldsa65-verify | fastpq | c7g/c7i | 1.23 1.10 1.25 1.12 1.25 | 1.232 | 0–5 | **c7i** ahead |
| mldsa65-verify | fastpq | c7a/c7i | 0.78 0.63 0.71 0.64 0.71 | 0.711 | 5–0 | **c7a** ahead |
| mldsa65-verify | openssl | c7g/c7a | 0.87 0.87 0.87 0.87 0.87 | 0.868 | 5–0 | **c7g** ahead |
| mldsa65-verify | openssl | c7g/c7i | 0.60 0.63 0.66 0.64 0.66 | 0.637 | 5–0 | **c7g** ahead |
| mldsa65-verify | openssl | c7a/c7i | 0.69 0.73 0.76 0.73 0.76 | 0.734 | 5–0 | **c7a** ahead |
| sha3-256-64 | fastpq | c7g/c7a | 0.87 0.87 0.87 0.87 0.87 | 0.866 | 5–0 | **c7g** ahead |
| sha3-256-64 | fastpq | c7g/c7i | 0.64 0.60 0.63 0.61 0.61 | 0.613 | 5–0 | **c7g** ahead |
| sha3-256-64 | fastpq | c7a/c7i | 0.74 0.70 0.73 0.71 0.70 | 0.707 | 5–0 | **c7a** ahead |
| sha3-256-64 | openssl | c7g/c7a | 0.69 0.81 0.83 0.82 0.83 | 0.821 | 5–0 | **c7g** ahead |
| sha3-256-64 | openssl | c7g/c7i | 0.56 0.54 0.56 0.55 0.56 | 0.561 | 5–0 | **c7g** ahead |
| sha3-256-64 | openssl | c7a/c7i | 0.81 0.66 0.68 0.67 0.68 | 0.681 | 5–0 | **c7a** ahead |
| sha3-256-4096 | fastpq | c7g/c7a | 0.77 0.93 0.93 0.93 0.93 | 0.929 | 5–0 | **c7g** ahead |
| sha3-256-4096 | fastpq | c7g/c7i | 0.82 0.80 0.84 0.81 0.84 | 0.820 | 5–0 | **c7g** ahead |
| sha3-256-4096 | fastpq | c7a/c7i | 1.07 0.86 0.91 0.87 0.91 | 0.906 | 4–1 | **c7a** ahead |
| sha3-256-4096 | openssl | c7g/c7a | 0.65 0.84 0.83 0.84 0.84 | 0.837 | 5–0 | **c7g** ahead |
| sha3-256-4096 | openssl | c7g/c7i | 0.56 0.53 0.56 0.54 0.56 | 0.555 | 5–0 | **c7g** ahead |
| sha3-256-4096 | openssl | c7a/c7i | 0.87 0.64 0.67 0.64 0.67 | 0.666 | 5–0 | **c7a** ahead |

## Library effect: OpenSSL cost / fastpq cost, per family (median over cohorts)

| operation | c7g | c7a | c7i |
|---|---|---|---|
| mlkem768-decaps | 5.0× | 11.2× | 12.1× |
| mlkem768-encaps | 4.8× | 10.6× | 10.0× |
| mlkem768-keygen | 4.3× | 7.3× | 8.8× |
| mlkem768-decaps-prepared | 5.8× | 10.6× | 11.9× |
| mlkem768-encaps-prepared | 6.5× | 15.5× | 19.2× |
| mlkem768-keygen-decaps | 4.8× | 8.5× | 9.9× |
| mldsa65-keygen | 5.8× | 12.4× | 12.2× |
| mldsa65-sign | 13.8× | 28.4× | 21.9× |
| mldsa65-sign-prepared | 16.0× | 31.7× | 23.9× |
| mldsa65-verify | 5.9× | 11.9× | 11.1× |
| sha3-256-64 | 1.1× | 1.1× | 1.2× |
| sha3-256-4096 | 1.3× | 1.4× | 1.9× |

## Between-host variation (coefficient of variation of cost across cohorts)

| family | library | median CV over operations | max CV (operation) |
|---|---|---|---|
| c7g | fastpq | 0.0% | 0.4% (mlkem768-decaps-prepared) |
| c7g | openssl | 0.1% | 0.4% (mlkem768-encaps) |
| c7a | fastpq | 0.2% | 8.4% (mlkem768-encaps) |
| c7a | openssl | 6.9% | 11.2% (sha3-256-4096) |
| c7i | fastpq | 2.5% | 6.0% (mldsa65-sign-prepared) |
| c7i | openssl | 2.0% | 3.4% (mldsa65-verify) |

## Primary endpoint: ML-KEM-768 decaps from an encoded key

- fastpq: c7a ($0.057/10⁹) < c7i ($0.082/10⁹) < c7g ($0.112/10⁹)
- openssl: c7g ($0.562/10⁹) < c7a ($0.644/10⁹) < c7i ($1.023/10⁹)
- 10,000 decaps/s for a month on the cheapest family (fastpq, c7a): about $1.51 of compute
- 10,000 decaps/s for a month on the cheapest family (openssl, c7g): about $14.78 of compute
