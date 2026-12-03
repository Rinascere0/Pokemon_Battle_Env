/* The frames of an animated sprite (pkm/<name>.gif), decoded here.
   A page shows a GIF with an <img> and the browser animates it; a canvas that draws the Pokémon -- to
   move it, tint it or flash it as a move is played (web/fx.js) -- needs the frame that is on show, and
   drawImage() gives only the first one of an animated <img>.  So the file is read as what it is: the
   blocks of a GIF89a, each picture's LZW-compressed indices drawn over the one before as its disposal
   says.  PBE.gif.decode(bytes) answers {width, height, loops, frames: [{delay, data}]}: ``delay`` in
   milliseconds, ``data`` the RGBA of the whole picture once that frame is drawn, as ImageData takes it
   (``loops``: how often it runs from the first frame, 0 for ever, 1 when the file does not say). */
(function (root) {
  'use strict';
  var PBE = root.PBE = root.PBE || {};

  var TRAILER = 0x3B, EXTENSION = 0x21, IMAGE = 0x2C, CONTROL = 0xF9, APPLICATION = 0xFF;

  function decode(bytes) {
    var at = 0, width, height, flags, global, out, frames, loops, delay, transparent, disposal, kept;
    function u8() { return bytes[at++]; }
    function u16() { return bytes[at++] | (bytes[at++] << 8); }
    function table(size) {                             // a colour table: size entries of three bytes
      var colors = new Uint8Array(size * 3), i;
      for (i = 0; i < colors.length; i++) colors[i] = bytes[at++];
      return colors;
    }
    function blocks() {                                // what the sub-blocks that follow hold, as one
      var parts = [], n, length = 0, all, i;
      while ((n = u8()) > 0) {
        parts.push(bytes.subarray(at, at + n));
        at += n;
      }
      if (parts.length === 1) return parts[0];
      for (i = 0; i < parts.length; i++) length += parts[i].length;
      all = new Uint8Array(length);
      for (i = 0, length = 0; i < parts.length; length += parts[i].length, i++) all.set(parts[i], length);
      return all;
    }
    if (String.fromCharCode(bytes[0], bytes[1], bytes[2]) !== 'GIF' || bytes.length < 13) throw new Error('not a GIF');
    at = 6;                                            // GIF87a or GIF89a, and the screen's size
    width = u16();
    height = u16();
    flags = u8();
    at += 2;                                           // the background colour and the aspect ratio
    global = flags & 0x80 ? table(2 << (flags & 7)) : null;
    out = new Uint8ClampedArray(width * height * 4);   // the picture as it is
    frames = [];
    loops = 1;
    delay = 0;
    transparent = -1;
    disposal = 0;
    while (at < bytes.length) {
      var block = bytes[at++], left, top, w, h, f, colors, indices, minCode, x, y, to, from, row, index;
      if (block === TRAILER) break;
      if (block === EXTENSION) {
        var label = u8(), data = blocks();
        if (label === CONTROL && data.length >= 4) {   // of the picture that follows
          delay = 10 * (data[1] | (data[2] << 8));
          transparent = data[0] & 1 ? data[3] : -1;
          disposal = (data[0] >> 2) & 7;
        } else if (label === APPLICATION && data.length >= 14 && data[11] === 1 &&
                   String.fromCharCode.apply(null, data.subarray(0, 11)) === 'NETSCAPE2.0') {
          loops = data[12] | (data[13] << 8);          // how often it runs: 0 is for ever
        }
        continue;
      }
      if (block !== IMAGE) break;                      // what the file does not say it has is the end
      left = u16();
      top = u16();
      w = u16();
      h = u16();
      f = u8();
      colors = f & 0x80 ? table(2 << (f & 7)) : global;
      minCode = u8();                                  // the bits an index needs, at least two
      indices = lzw(blocks(), minCode, w * h);
      if (disposal === 3) kept = out.slice();          // the picture as it is comes back when this frame is done
      for (y = 0; y < h && top + y < height; y++) {
        row = f & 0x40 ? interlaced(y, h) : y;         // interlaced: the even lines, then every fourth, every other
        if (top + row >= height) continue;
        to = ((top + row) * width + left) * 4;
        from = y * w;
        for (x = 0; x < w && left + x < width; x++, to += 4, from++) {
          index = indices[from];
          if (index === transparent) continue;         // what was there shows through
          out[to] = colors[index * 3];
          out[to + 1] = colors[index * 3 + 1];
          out[to + 2] = colors[index * 3 + 2];
          out[to + 3] = 255;
        }
      }
      frames.push({delay: delay, data: out.slice()});
      if (disposal === 2) {                            // the background again: nothing of the picture
        for (y = 0; y < h && top + y < height; y++) {
          to = ((top + y) * width + left) * 4 + 3;
          for (x = 0; x < w && left + x < width; x++, to += 4) out[to] = 0;
        }
      } else if (disposal === 3) {
        out = kept;
      }
      disposal = 0;
    }
    if (!frames.length) throw new Error('a GIF without a picture');
    return {width: width, height: height, loops: loops, frames: frames};
  }

  // The line a row of an interlaced picture is: rows 0, 8, 16, ... then 4, 12, ..., then 2, 6, ..., then the rest
  function interlaced(y, h) {
    var band = (h + 7) >> 3;
    if (y < band) return y * 8;
    y -= band;
    band = (h + 3) >> 3;
    if (y < band) return 4 + y * 8;
    y -= band;
    band = (h + 1) >> 2;
    if (y < band) return 2 + y * 4;
    return 1 + (y - band) * 2;
  }

  // LZW as a GIF has it: codes of at least one bit more than an index needs, a table of what each code
  // stands for that grows with what is read (a code equal to the next free one is the sequence before it
  // with that one's first index at the end), the clear code starting the table over and the end code
  // ending the picture.  A code is stored as the code it continues and the index it ends with.
  function lzw(data, minCode, count) {
    var clear = 1 << minCode, end = clear + 1, size = minCode + 1, next = end + 1;
    var out = new Uint8Array(count), written = 0, code = 0, bits = 0, pos = 0;
    var prefix = new Uint16Array(4096), suffix = new Uint8Array(4096), stack = new Uint8Array(4097);
    var prev = -1, prevFirst = 0, i, one, read, first, n;
    while (written < count) {
      while (bits < size) {                            // the next code, its least significant bit first
        if (pos >= data.length) return out;
        code |= data[pos++] << bits;
        bits += 8;
      }
      one = code & (1 << size) - 1;
      code >>= size;
      bits -= size;
      if (one === end) break;
      if (one === clear) {                             // the table as it was, and no sequence on the go
        size = minCode + 1;
        next = end + 1;
        prev = -1;
        continue;
      }
      read = one;
      n = 0;
      if (one === next) {                              // the sequence read before, with its first index once more
        if (prev < 0) break;                           // (nothing was read before it: the file is broken)
        stack[n++] = prevFirst;
        one = prev;
      } else if (one > next) {
        break;
      }
      for (i = one; i >= clear; i = prefix[i]) stack[n++] = suffix[i];     // the sequence, its end first
      stack[n++] = i;
      first = i;                                       // the index the sequence starts with
      while (n > 0) out[written++] = stack[--n];
      if (prev >= 0 && next < 4096) {                  // the sequence before it, ending with this one's first
        prefix[next] = prev;
        suffix[next] = first;
        next++;
        if (next === 1 << size && size < 12) size++;   // the next code to be given needs another bit
      }
      prev = read;
      prevFirst = first;
    }
    return out;
  }

  PBE.gif = {decode: decode};
})(typeof window !== 'undefined' ? window : globalThis);
