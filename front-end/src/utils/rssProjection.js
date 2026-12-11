/** Client-side RSS growth projection (mirrors retirement_savings.services). */

const DAYS_PER_YEAR = 365
const DAYS_PER_MONTH = DAYS_PER_YEAR / 12
export const RSS_PROJECTION_YEARS = [1, 5, 10]

export function projectPotBalance({
  startingBalance = 0,
  monthlyContribution = 0,
  annualRate = 12.47,
  years = 1,
} = {}) {
  const start = Math.max(0, Number(startingBalance) || 0)
  const monthly = Math.max(0, Number(monthlyContribution) || 0)
  const rate = Number(annualRate) || 0
  const nYears = Math.max(0, Math.floor(Number(years) || 0))
  const daily = rate / 100 / DAYS_PER_YEAR
  const monthFactor = (1 + daily) ** DAYS_PER_MONTH

  let balance = start
  let totalContributed = 0
  for (let i = 0; i < nYears * 12; i += 1) {
    balance *= monthFactor
    if (monthly > 0) {
      balance += monthly
      totalContributed += monthly
    }
  }

  const interestEarned = Math.max(0, balance - start - totalContributed)
  return {
    years: nYears,
    months: nYears * 12,
    balance,
    totalContributed,
    interestEarned,
    startingBalance: start,
    monthlyContribution: monthly,
  }
}

export function buildProjectionHorizons({
  startingBalance,
  monthlyContribution,
  annualRate,
  yearsList = RSS_PROJECTION_YEARS,
} = {}) {
  return yearsList.map((years) =>
    projectPotBalance({
      startingBalance,
      monthlyContribution,
      annualRate,
      years,
    }),
  )
}
