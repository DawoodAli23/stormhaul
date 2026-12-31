import type { HeatLayer, RiskLevel } from '../types'

export const RISK_LEVELS: { label: string; color: string }[] = [
  { label: 'Low', color: '#2f9c95' },
  { label: 'Moderate', color: '#f3c12f' },
  { label: 'High', color: '#ee7a1c' },
  { label: 'Severe', color: '#c81e2b' },
  { label: 'No travel', color: '#5c1a78' },
]

export const riskColor = (level: RiskLevel) => RISK_LEVELS[level].color
export const riskLabel = (level: RiskLevel) => RISK_LEVELS[level].label

/** Range of readings for each risk level, for the map key. */
export const LAYER_KEYS: Record<HeatLayer, { name: string; unit: string; ranges: string[] }> = {
  risk: { name: 'Risk', unit: '', ranges: RISK_LEVELS.map((level) => level.label) },
  wind: { name: 'Wind', unit: 'mph', ranges: ['Under 25', '25 to 34', '35 to 44', '45 to 54', '55 and up'] },
  rain: {
    name: 'Rain',
    unit: 'in/hr',
    ranges: ['Under 0.10', '0.10 to 0.25', '0.25 to 0.50', '0.50 to 1.00', 'Over 1.00'],
  },
  snow: {
    name: 'Snow',
    unit: 'in/hr',
    ranges: ['Under 0.5', '0.5 to 1.0', '1.0 to 2.0', '2.0 to 3.0', 'Over 3.0'],
  },
}
