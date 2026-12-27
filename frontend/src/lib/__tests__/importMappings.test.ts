import { describe, expect, it } from 'vitest'
import { BANK_PRESETS, BLANK_MAPPING, formatOf, mappingProblem, previewFields } from '@/lib/importMappings'

describe('statement helpers', () => {
  it('reads the format from the file name', () => {
    expect(formatOf('Statement.OFX')).toBe('ofx')
    expect(formatOf('a.qfx')).toBe('ofx')
    expect(formatOf('a.qif')).toBe('qif')
    expect(formatOf('a.csv')).toBe('csv')
    expect(formatOf('a.txt')).toBe('csv')
    expect(formatOf('Card-Statement.PDF')).toBe('pdf')
  })
  it('sends only the format for a PDF', () => {
    expect(previewFields(BLANK_MAPPING, 'pdf', 'dmy')).toEqual({ format: 'pdf' })
  })
  it('needs a date, a description and an amount (or debit and credit)', () => {
    expect(mappingProblem(BLANK_MAPPING)).toBeNull()
    expect(mappingProblem({ ...BLANK_MAPPING, date: ' ' })).toMatch(/date/i)
    expect(mappingProblem({ ...BLANK_MAPPING, payee: '' })).toMatch(/description/i)
    expect(mappingProblem({ ...BLANK_MAPPING, amount: '' })).toMatch(/amount column/i)
    expect(mappingProblem({ ...BLANK_MAPPING, amount: '', debit: 'DR', credit: 'CR' })).toBeNull()
  })
  it('sends only the columns that are filled in', () => {
    expect(previewFields({ ...BLANK_MAPPING, notes: '', reference: 'Ref' }, 'csv', 'dmy')).toEqual({
      format: 'csv', date_column: 'Date', payee_column: 'Description', date_format: '%Y-%m-%d', skip_rows: '0',
      amount_column: 'Amount', reference_column: 'Ref',
    })
    expect(previewFields(BLANK_MAPPING, 'ofx', 'dmy')).toEqual({ format: 'ofx' })
    expect(previewFields(BLANK_MAPPING, 'qif', 'mdy')).toEqual({ format: 'qif', qif_date_order: 'mdy' })
  })
  it('ships complete presets for the four banks', () => {
    expect(BANK_PRESETS.map((b) => b.name)).toEqual(['HDFC Bank', 'ICICI Bank', 'State Bank of India', 'Axis Bank'])
    for (const b of BANK_PRESETS) {
      expect(mappingProblem(b.mapping)).toBeNull()
      expect(b.mapping.debit && b.mapping.credit).toBeTruthy()
    }
  })
})
