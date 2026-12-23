import { MAX_KANTE, zielgroesse } from './bild'

describe('zielgroesse', () => {
  it('verkleinert Querformat auf die längste Kante', () => {
    expect(zielgroesse(4032, 3024)).toEqual({ breite: MAX_KANTE, hoehe: 960 })
  })

  it('verkleinert Hochformat auf die längste Kante', () => {
    expect(zielgroesse(3024, 4032)).toEqual({ breite: 960, hoehe: MAX_KANTE })
  })

  it('vergrößert kleine Bilder nicht', () => {
    expect(zielgroesse(640, 480)).toEqual({ breite: 640, hoehe: 480 })
  })
})
