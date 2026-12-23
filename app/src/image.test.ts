import { MAX_EDGE, targetSize } from './image'

describe('targetSize', () => {
  it('shrinks landscape to the longest edge', () => {
    expect(targetSize(4032, 3024)).toEqual({ width: MAX_EDGE, height: 960 })
  })

  it('shrinks portrait to the longest edge', () => {
    expect(targetSize(3024, 4032)).toEqual({ width: 960, height: MAX_EDGE })
  })

  it('does not enlarge small images', () => {
    expect(targetSize(640, 480)).toEqual({ width: 640, height: 480 })
  })
})
