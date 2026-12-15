import { qrMatrix, reedSolomon } from './qr-code';

describe('qr-code', () => {
  it('matches the published Reed-Solomon codewords for a version 1-M symbol', () => {
    const data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17];

    expect(reedSolomon(data, 10)).toEqual([196, 35, 39, 119, 235, 215, 231, 226, 93, 23]);
  });

  it('picks the smallest version that fits the text', () => {
    expect(qrMatrix('a'.repeat(14)).length).toBe(21);
    expect(qrMatrix('a'.repeat(15)).length).toBe(25);
    expect(() => qrMatrix('a'.repeat(400))).toThrowError('Text is too long for a QR code');
  });
});
