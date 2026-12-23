import { http, HttpResponse } from 'msw'
import type { Analysis, UploadTarget } from './types'

// Mock backend for development and tests. Made-up examples, no call to AWS.
// The three answers come in turn, so every check status can be seen.
// Texts shown to the user stay German.

export const EXAMPLES: Analysis[] = [
  {
    id: 'example-approval',
    recognition: {
      item: 'Toaster',
      category: 'electrical_device',
      condition: 'used',
      has_battery: false,
      confidence: 'high',
    },
    proposal: {
      action: 'dispose',
      disposal_route: 'recycling_center',
      citation: {
        waste_type: 'Elektrokleingeräte',
        disposal: 'Wertstoffhof',
        source: 'Abfall-ABC',
      },
      reasoning: 'Kleine Elektrogeräte nimmt der Wertstoffhof an.',
    },
    check: {
      status: 'approval_possible',
      reason: 'Laut Abfall-ABC: Elektrokleingeräte → Wertstoffhof.',
      rule: null,
    },
  },
  {
    id: 'example-referral',
    recognition: {
      item: 'Akku',
      category: 'battery',
      condition: 'damaged',
      has_battery: true,
      confidence: 'high',
    },
    proposal: {
      action: 'dispose',
      disposal_route: 'residual_waste_bin',
      citation: null,
      reasoning: 'Ohne Beleg.',
    },
    check: {
      status: 'referral',
      reason:
        'Für diesen Gegenstand ist keine passende Regel belegt. Bitte bei der Abfallberatung nachfragen.',
      rule: 'no_citation',
    },
  },
  {
    id: 'example-new-photo',
    recognition: {
      item: 'unklar',
      category: 'other',
      condition: 'unclear',
      has_battery: false,
      confidence: 'low',
    },
    proposal: { action: 'donate', disposal_route: null, citation: null, reasoning: 'Unklar.' },
    check: {
      status: 'new_photo',
      reason:
        'Der Gegenstand ist nicht sicher erkannt. Bitte ein neues Foto oder eine kurze Beschreibung.',
      rule: 'uncertain_recognition',
    },
  },
]

export function handlers(examples: Analysis[] = EXAMPLES) {
  let next = 0
  return [
    http.post('/api/upload-target', () =>
      HttpResponse.json<UploadTarget>({ url: '/mock/upload', key: 'photo-1' }),
    ),
    http.put('/mock/upload', () => new HttpResponse(null, { status: 200 })),
    http.post('/api/analysis', () => {
      const analysis = examples[next % examples.length]
      next += 1
      return HttpResponse.json(analysis)
    }),
    http.post('/api/decision', () => new HttpResponse(null, { status: 204 })),
  ]
}
