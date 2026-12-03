/** Display names and plain-language explanations of every criterion. Thresholds live in Settings. */

export const ruleNames: Record<string, string> = {
  'U-01': 'Eligible stock',
  'U-02': 'Minimum price',
  'U-03': 'Liquidity',
  'U-04': 'Market cap floor',
  'U-05': 'Quarter history',
  'KO-01': 'Debt load',
  'KO-02': 'Cash runway',
  'KO-03': 'Share dilution',
  'G-01': 'Revenue growth',
  'G-02': 'EPS growth',
  'G-03': 'Growth acceleration',
  'G-04': 'Estimate revisions',
  'G-05': 'Earnings surprise',
  'Q-01': 'Return on capital',
  'Q-02': 'Gross margin',
  'Q-03': 'Operating margin',
  'Q-04': 'Cash conversion',
  'Q-05': 'Free cash flow',
  'Q-06': 'Share dilution',
  'Q-07': 'Insider ownership or purchases',
  'V-01': 'Valuation rank',
  'V-02': 'Forward PEG',
  'V-03': 'Rule of 40',
  'V-04': 'Growth implied by price',
  'M-01': 'Relative strength rank',
  'M-02': 'Price trend',
  'M-03': 'Near yearly high',
  'M-04': 'Institutional ownership and purchases',
  'M-05': 'Sector strength',
  'M-06': 'Post-earnings price and volume',
  'T-01': 'Market regime',
  'T-02': 'Price trend',
  'T-03': 'Relative strength line',
  'T-04': 'Position against the pivot',
  'T-05': 'Volume confirmation',
  'T-06': 'Earnings window',
}

const about: Record<string, string> = {
  // iGrowth Picking, by the name the analysis reports (growth names end with the basis: QOQ or YOY).
  'Sales growth':
    'Revenue growth against the previous quarter (QOQ) or the same quarter a year ago (YOY). A growth company must keep selling more.',
  'EPS growth':
    'Growth of earnings per share on the same basis as sales. Shows whether growth turns into profit for shareholders.',
  ROE: 'Return on equity: net income divided by shareholders’ equity. Measures how efficiently the company uses its capital.',
  'Institutional own %':
    'Share of the stock held by funds and institutions. A low share leaves room for future institutional buying to push the price.',
  'Institutional transactions':
    'Change in institutional holdings over recent months. Positive means funds are buying the stock.',
  'Dividend yield':
    'Annual dividend as a percentage of the price. Growth companies should reinvest their profits instead of paying them out.',
  'Market cap':
    'Company value on the stock market. Micro, small and mid caps have more room to grow; nano caps are very risky.',
  'Next earnings':
    'Days to the next quarterly report. Buying just before a report exposes the position to a sudden gap.',
  'After last earnings':
    'Sessions since the last report. Wait for the market’s reaction first: longer when the price moved strongly.',
  'Relative strength vs S&P 500 (w)':
    'Weekly ratio of the stock to the S&P 500, compared with its 52-week average. Above average means the stock beats the market.',
  'Donchian 10w':
    'Whether the last weekly close broke above the highest high of the previous 10 weeks: the breakout signal.',
  'Consolidation 10w':
    'Depth of the 10-week base before the breakout, from its high to its low. A shallow base shows controlled selling.',
  'Breakout volume':
    'Volume of the breakout week against the base’s weekly average. Higher volume confirms that buyers are behind the move.',
  'DMI 18d':
    'Directional Movement Index over 18 days. A rising ADX below both +DI and -DI marks a trend that is starting.',
  'SMA 200d':
    'Price against its 200-day moving average. Above it, the long-term trend is up.',
  Quality:
    'Return on invested capital and the 1-year change in operating margin. Used to rank stocks; it never changes the verdict.',

  // iGrowth+ universe and exclusions.
  'U-01': 'US-listed common stock. ETFs, funds, pre-merger SPACs, preferred shares and warrants are excluded.',
  'U-02': 'Last close at or above the minimum price. Filters out penny stocks.',
  'U-03': 'Average daily traded value. Enough liquidity to enter and exit without moving the price.',
  'U-04': 'Market capitalization at or above the floor. Very small companies are too risky.',
  'U-05': 'Enough consecutive quarterly reports on SEC EDGAR to measure growth and trends.',
  'KO-01': 'Net debt divided by EBITDA. Too much debt excludes the stock.',
  'KO-02':
    'Years the company can fund its cash burn with the cash it holds. Not applicable when operating cash flow is not negative.',
  'KO-03': 'Year-over-year growth of diluted shares. Heavy dilution shrinks each shareholder’s stake.',

  // iGrowth+ scorecard.
  'G-01':
    'Year-over-year revenue growth. With Yahoo, the latest quarter; with SEC EDGAR, the last three quarters, giving partial credit.',
  'G-02': 'Year-over-year growth of earnings per share, measured like revenue growth.',
  'G-03': 'Whether revenue and EPS growth are speeding up compared with the previous quarter.',
  'G-04': 'Recent changes in analysts’ EPS estimates for this year and next year. Upward revisions earn points.',
  'G-05': 'Reported earnings against analysts’ expectations.',
  'Q-01':
    'Return on invested capital. Without ROIC, return on equity with a leverage limit is used instead.',
  'Q-02': 'Change in gross margin against a year ago. A stable or rising margin shows pricing power.',
  'Q-03': 'Change in operating margin against a year ago. Rising means growth comes with efficiency.',
  'Q-04': 'Operating cash flow divided by net income. Shows whether reported profit turns into cash.',
  'Q-05': 'Positive free cash flow, or improving when it is still negative.',
  'Q-06': 'Year-over-year growth of diluted shares, within the quality limit.',
  'Q-07': 'Share held by insiders, or net insider buying. Management with its own money at stake.',
  'V-01':
    'EV/EBIT (or EV/Sales) percentile among comparable stocks in the Screener sample. Only the most expensive ones fail.',
  'V-02': 'Price/earnings divided by expected EPS growth. Lower means you pay less for the same growth.',
  'V-03': 'Revenue growth plus free cash flow margin. Balances growth with profitability.',
  'V-04': 'Growth the current price already assumes, from a reverse discounted cash flow. Lower is safer.',
  'M-01': '12-month return against the S&P 500, skipping the last month, ranked within the sample.',
  'M-02': 'Price above the short and long moving averages, with the long average rising.',
  'M-03': 'Price close to its high of the last year. Leaders tend to trade near their highs.',
  'M-04':
    'Institutional ownership below the limit, leaving room for funds to buy. With SEC EDGAR, institutions must also be adding shares.',
  'M-05': 'Whether the stock’s sector ranks among the strongest in the sample.',
  'M-06': 'Price gap and volume after the last report. A strong, held reaction adds a bonus.',
  'T-01': 'Market regime from the S&P 500 and the other indexes against their moving averages. Risk-off blocks entries.',
  'T-02': 'Price trend: above the 200-day average, ideally with short and long averages in order and rising.',
  'T-03': 'Weekly relative strength line against the S&P 500, above its average.',
  'T-04': 'Distance of the price from the pivot. The entry zone runs from just below to slightly above the pivot.',
  'T-05': 'A confirmed setup, or an up day on above-average volume.',
  'T-06': 'No quarterly report due during the earnings blackout window.',
}

/** Explanation for a criterion code (iGrowth+) or name (iGrowth Picking), if one is known. */
export function criterionInfo(key: string): string | undefined {
  return about[key] ?? about[key.replace(/ (QOQ|YOY)$/, '')]
}
