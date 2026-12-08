// Reviewed UTC rollover horizon; storage schema remains unchanged.
export const PORT_MAX_OBSERVATIONS=330;
export function portYear(checkedAt){
  if(typeof checkedAt!=="string"||!Number.isFinite(Date.parse(checkedAt))||new Date(checkedAt).toISOString()!==checkedAt)throw Error("invalid-check-time");
  const year=Number(checkedAt.slice(0,4));
  if(year!==2026&&year!==2027)throw Error("year-review-required");
  return year;
}
export function portUrl(year){
  if(year!==2026&&year!==2027)throw Error("year-review-required");
  return "https://api.worldbank.org/v2/country/WLD;CHN;SGP;USA;NLD;DEU;NOR;SWE;DNK;GBR;JPN;KOR;IND;ARE;VNM/indicator/IS.SHP.GOOD.TU?format=json&per_page=2000&date=2005%3A"+year;
}
