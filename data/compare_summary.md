# Gate vs no-gate comparison

Resolved questions forecast by both bots: 3

## all
- spot baseline score (primary metric): n=3, mean(gated - ungated) = +3.84, 95% CI [+nan, +nan], gated better on 2, worse on 0
- spot peer score (asymmetric, for reference): n=3, mean(gated - ungated) = +7.21, 95% CI [+nan, +nan], gated better on 2, worse on 0
- local log score (binary/MC): n=3, mean(gated - ungated) = +3.84, 95% CI [+nan, +nan], gated better on 2, worse on 0

## gate intervened
- spot baseline score (primary metric): n=1, mean(gated - ungated) = +0.00, 95% CI [+nan, +nan], gated better on 0, worse on 0
- spot peer score (asymmetric, for reference): n=1, mean(gated - ungated) = +0.00, 95% CI [+nan, +nan], gated better on 0, worse on 0
- local log score (binary/MC): n=1, mean(gated - ungated) = +0.00, 95% CI [+nan, +nan], gated better on 0, worse on 0

## gate did not intervene
- spot baseline score (primary metric): n=2, mean(gated - ungated) = +5.76, 95% CI [+nan, +nan], gated better on 2, worse on 0
- spot peer score (asymmetric, for reference): n=2, mean(gated - ungated) = +10.82, 95% CI [+nan, +nan], gated better on 2, worse on 0
- local log score (binary/MC): n=2, mean(gated - ungated) = +5.76, 95% CI [+nan, +nan], gated better on 2, worse on 0

Pairs left out because the two bots used different models: 0
Positive mean = the gate helped. A CI that crosses 0 means no clear difference yet.
