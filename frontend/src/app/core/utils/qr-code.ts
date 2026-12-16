/**
 * Minimal QR encoder (byte mode, error correction level M, versions 1-13).
 * Runs in the browser so the MFA secret is never sent to a third party.
 */

// [error correction codewords per block, number of blocks] for versions 1-13.
const BLOCKS: readonly (readonly [number, number])[] = [
  [10, 1], [16, 1], [26, 1], [18, 2], [24, 2], [16, 4], [18, 4],
  [22, 4], [22, 5], [26, 5], [30, 5], [22, 8], [22, 9],
];

const FORMAT_LEVEL_M = 0;

function multiply(x: number, y: number): number {
  let z = 0;
  for (let i = 7; i >= 0; i--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> i) & 1) * x;
  }
  return z;
}

export function reedSolomon(data: number[], degree: number): number[] {
  const divisor = new Array<number>(degree).fill(0);
  divisor[degree - 1] = 1;
  let root = 1;
  for (let i = 0; i < degree; i++) {
    for (let j = 0; j < degree; j++) {
      divisor[j] = multiply(divisor[j], root) ^ (divisor[j + 1] ?? 0);
    }
    root = multiply(root, 2);
  }

  const remainder = new Array<number>(degree).fill(0);
  for (const byte of data) {
    const factor = byte ^ (remainder.shift() as number);
    remainder.push(0);
    divisor.forEach((coefficient, i) => (remainder[i] ^= multiply(coefficient, factor)));
  }
  return remainder;
}

function totalCodewords(version: number): number {
  let modules = (16 * version + 128) * version + 64;
  if (version >= 2) {
    const align = Math.floor(version / 7) + 2;
    modules -= (25 * align - 10) * align - 55;
  }
  if (version >= 7) modules -= 36;
  return Math.floor(modules / 8);
}

function countBits(version: number): number {
  return version < 10 ? 8 : 16;
}

function dataCodewords(bytes: Uint8Array, version: number): number[] {
  const [ecLength, blocks] = BLOCKS[version - 1];
  const capacity = totalCodewords(version) - ecLength * blocks;
  const bits: number[] = [];
  const append = (value: number, length: number) => {
    for (let i = length - 1; i >= 0; i--) bits.push((value >>> i) & 1);
  };

  append(0b0100, 4);
  append(bytes.length, countBits(version));
  bytes.forEach((byte) => append(byte, 8));
  append(0, Math.min(4, capacity * 8 - bits.length));
  append(0, (8 - (bits.length % 8)) % 8);

  const words: number[] = [];
  for (let i = 0; i < bits.length; i += 8) {
    words.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  }
  for (let pad = 0xec; words.length < capacity; pad ^= 0xec ^ 0x11) words.push(pad);
  return words;
}

function interleave(data: number[], version: number): number[] {
  const [ecLength, count] = BLOCKS[version - 1];
  const total = totalCodewords(version);
  const shortBlocks = count - (total % count);
  const shortLength = Math.floor(total / count) - ecLength;

  let offset = 0;
  const blocks = Array.from({ length: count }, (_, i) => {
    const length = shortLength + (i < shortBlocks ? 0 : 1);
    const words = data.slice(offset, (offset += length));
    return { words, ec: reedSolomon(words, ecLength) };
  });

  const result: number[] = [];
  for (let i = 0; i <= shortLength; i++) {
    blocks.forEach((block) => i < block.words.length && result.push(block.words[i]));
  }
  for (let i = 0; i < ecLength; i++) {
    blocks.forEach((block) => result.push(block.ec[i]));
  }
  return result;
}

function draw(codewords: number[], version: number): boolean[][] {
  const size = version * 4 + 17;
  const grid = Array.from({ length: size }, () => new Array<boolean>(size).fill(false));
  const reserved = grid.map((row) => [...row]);
  const set = (x: number, y: number, dark: boolean) => {
    grid[y][x] = dark;
    reserved[y][x] = true;
  };
  const square = (cx: number, cy: number, radius: number, isDark: (ring: number) => boolean) => {
    for (let dy = -radius; dy <= radius; dy++) {
      for (let dx = -radius; dx <= radius; dx++) {
        const x = cx + dx;
        const y = cy + dy;
        if (x >= 0 && x < size && y >= 0 && y < size) {
          set(x, y, isDark(Math.max(Math.abs(dx), Math.abs(dy))));
        }
      }
    }
  };

  // Timing patterns, then finder patterns (with separators) over the top.
  for (let i = 0; i < size; i++) {
    set(6, i, i % 2 === 0);
    set(i, 6, i % 2 === 0);
  }
  for (const [x, y] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
    square(x, y, 4, (ring) => ring !== 2 && ring !== 4);
  }

  if (version >= 2) {
    const count = Math.floor(version / 7) + 2;
    const step = Math.ceil((version * 4 + 4) / (count * 2 - 2)) * 2;
    const positions = [6];
    for (let pos = size - 7; positions.length < count; pos -= step) positions.splice(1, 0, pos);
    positions.forEach((x, i) =>
      positions.forEach((y, j) => {
        const onFinder = (i === 0 && j === 0) || (i === 0 && j === count - 1) || (i === count - 1 && j === 0);
        if (!onFinder) square(x, y, 2, (ring) => ring !== 1);
      }),
    );
  }

  // Format information for mask pattern 0.
  const format = FORMAT_LEVEL_M << 3;
  let formatRemainder = format;
  for (let i = 0; i < 10; i++) formatRemainder = (formatRemainder << 1) ^ ((formatRemainder >>> 9) * 0x537);
  const formatBits = ((format << 10) | formatRemainder) ^ 0x5412;
  const bit = (value: number, i: number) => ((value >>> i) & 1) === 1;
  for (let i = 0; i <= 5; i++) set(8, i, bit(formatBits, i));
  set(8, 7, bit(formatBits, 6));
  set(8, 8, bit(formatBits, 7));
  set(7, 8, bit(formatBits, 8));
  for (let i = 9; i < 15; i++) set(14 - i, 8, bit(formatBits, i));
  for (let i = 0; i < 8; i++) set(size - 1 - i, 8, bit(formatBits, i));
  for (let i = 8; i < 15; i++) set(8, size - 15 + i, bit(formatBits, i));
  set(8, size - 8, true);

  if (version >= 7) {
    let remainder = version;
    for (let i = 0; i < 12; i++) remainder = (remainder << 1) ^ ((remainder >>> 11) * 0x1f25);
    const versionBits = (version << 12) | remainder;
    for (let i = 0; i < 18; i++) {
      const a = size - 11 + (i % 3);
      const b = Math.floor(i / 3);
      set(a, b, bit(versionBits, i));
      set(b, a, bit(versionBits, i));
    }
  }

  // Data is written in a zigzag of two-module columns, masked as it goes.
  let index = 0;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let step = 0; step < size; step++) {
      for (const x of [right, right - 1]) {
        const y = ((right + 1) & 2) === 0 ? size - 1 - step : step;
        if (reserved[y][x]) continue;
        const dark = bit(codewords[index >>> 3] ?? 0, 7 - (index & 7));
        grid[y][x] = dark !== ((x + y) % 2 === 0);
        index++;
      }
    }
  }
  return grid;
}

/** Returns the module grid (true = dark) for the text, without the quiet zone. */
export function qrMatrix(text: string): boolean[][] {
  const bytes = new TextEncoder().encode(text);
  const version =
    BLOCKS.findIndex(([ecLength, blocks], i) => {
      const capacity = totalCodewords(i + 1) - ecLength * blocks;
      return 4 + countBits(i + 1) + bytes.length * 8 <= capacity * 8;
    }) + 1;
  if (version === 0) {
    throw new Error('Text is too long for a QR code');
  }
  return draw(interleave(dataCodewords(bytes, version), version), version);
}
