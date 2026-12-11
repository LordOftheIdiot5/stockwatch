// Exact A02 scoped contract 0b234d66d5a99937b222ee690f2cce3aec550da2, read-only presentation metadata only.
export const scopes=Object.freeze({
  "identity": "listing",
  "price": "listing",
  "historical_prices": "listing",
  "news": "issuer",
  "financials": "issuer",
  "sector": "issuer",
  "description": "issuer",
  "operating": "issuer",
  "issuer_identity": "issuer",
  "corporate_actions": "security",
  "earnings_dividends": "listing",
  "contracts_capacity": "issuer",
  "briefing": "issuer"
});
export const marketOnly=Object.freeze(["price","historical_prices","corporate_actions","earnings_dividends"]);
