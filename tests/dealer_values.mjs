import assert from "node:assert/strict";
import {
  completeTotal, currencyLegs, grouped, symbolRows, unpricedTrades,
} from "../frontend/src/pages/analytics/liveDealer.ts";
import { liveCountry } from "../frontend/src/pages/analytics/liveCountry.ts";
import { csvCell } from "../frontend/src/api/csv.ts";

assert.equal(csvCell("  =1+2"), '"\'  =1+2"');
assert.equal(csvCell(-1.23), '"-1.23"');
assert.equal(csvCell('Alex, "A"'), '"Alex, ""A"""');
assert.equal(csvCell(null), '""');

assert.equal(completeTotal([], "pnlUsd"), 0);
assert.equal(completeTotal([{ amount: 3 }, { amount: 0 }, { amount: -3 }], "amount"), 0);
assert.equal(completeTotal([{ amount: null }, { amount: 4 }], "amount"), null);
assert.equal(completeTotal([{ amount: 4 }, { amount: null }], "amount"), null);
assert.equal(completeTotal([{ amount: 4 }, { amount: "invalid" }], "amount"), null);
assert.equal(completeTotal([{ deposit: 4 }, { trade: 6 }], "deposit"), 4);
assert.equal(completeTotal([{ trade: 6 }], "deposit"), null);

const positions = [
  { symbol: "USDJPY", side: "buy", lots: 1, notionalUsd: 100000, floatingUsd: 1 },
  { symbol: "USDJPY", side: "sell", lots: 0.5, notionalUsd: null, floatingUsd: 2 },
];
const fills = [
  { symbol: "USDJPY", tradeVolumeUsd: 100, turnoverFractionA: 0.7, trades: 1, pnlUsd: 0 },
  { symbol: "EURUSD", tradeVolumeUsd: null, turnoverFractionA: 1, trades: 2, pnlUsd: -3 },
];
const [yen, euro] = symbolRows(positions, fills);
assert.equal(yen.netLots, 0.5);
assert.equal(yen.longVolumeUsd, 100000);
assert.equal(yen.netNotionalUsd, null);
assert.equal(yen.shortVolumeUsd, null);
assert.equal(yen.unrealisedUsd, -3);
assert.equal(yen.volumeAUsd, 70);
assert.equal(euro.netNotionalUsd, 0);
assert.equal(euro.tradeVolumeUsd, null);
assert.equal(euro.realisedUsd, -3);
assert.equal(unpricedTrades([...fills, { trades: 4, pnlUsd: null }]), 4);

const base = { baseCurrency: "EUR", quoteCurrency: "USD", netUnits: 100, priceCurrent: 1.1 };
const legs = currencyLegs([{ ...base, quoteUsdRate: 1 }, { ...base, quoteUsdRate: null }]);
const exposure = grouped(legs, ["asset"], ["netUnits", "netUsd"]);
assert.equal(exposure[0].netUnits, 200);
assert.ok(Math.abs(exposure[1].netUnits + 220) < 1e-8);
assert.ok(exposure.every((row) => row.netUsd === null));
assert.ok(currencyLegs([{ ...base, priceCurrent: null, quoteUsdRate: 1 }]).every((r) => r.netUsd === null));

const day = "2026-01-06";
const missing = { symbol: "EURUSD", country: "Test", day, trades: 1, unpriced: 1, pnlUsd: null,
  wins: null, tradeVolumeUsd: null };
const priced = { ...missing, unpriced: 0, wins: 0, tradeVolumeUsd: 1000, pnlUsd: 8 };
for (const trades of [[missing], [priced, missing], [missing, priced]]) {
  const report = liveCountry({ trades, positions: [], cash: [] }, day, day, day);
  assert.equal(report.symbols[0].clientWinRate, null);
  assert.equal(report.countries[0].unpriced, 1);
  assert.equal(report.days[0].volumeUsd, null);
}
assert.equal(liveCountry({ trades: [priced], positions: [], cash: [] }, day, day, day)
  .symbols[0].clientWinRate, 0);
console.log("Passed: Live valuation gaps, signed exposures, A/B volumes, excluded fills and missing win rates");
