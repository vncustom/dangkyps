// QC (iCheck) cho file HD .mxf, chay trong trinh duyet tren FILE GOC:
//  - doc header metadata MXF (KLV) de lay audio descriptor, aspect, timecode, thoi luong
//  - doc sequence header / extension MPEG-2 o khung hinh dau (do phan giai, fps, scan, field order, chroma)
//  - quet KLV toan file (cung luot doc voi MD5) de tinh bitrate video thuc te
// Khong phu thuoc DOM, chay duoc trong Web Worker va trong Node (de test).
(function (root) {
  'use strict';

  const u16 = (b, o) => (b[o] << 8) | b[o + 1];
  const u32 = (b, o) => ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0;
  const i64 = (b, o) => ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) * 4294967296 + u32(b, o + 4);
  const rational = (b) => (b.length >= 8 && u32(b, 4) ? { num: u32(b, 0), den: u32(b, 4) } : null);

  const match = (b, o, sig) => sig.every((x, i) => x === null || b[o + i] === x);
  const SMPTE = [0x06, 0x0e, 0x2b, 0x34];
  const PARTITION = [...SMPTE, 0x02, 0x05, 0x01, 0x01, 0x0d, 0x01, 0x02, 0x01, 0x01];
  const METADATA_SET = [...SMPTE, 0x02, 0x53, 0x01, 0x01, 0x0d, 0x01, 0x01, 0x01, 0x01, 0x01];
  const ESSENCE = [...SMPTE, 0x01, 0x02, 0x01, null, 0x0d, 0x01, 0x03, 0x01];

  const PICTURE_ITEMS = [0x15, 0x05];   // GC picture, D-10 picture
  const SOUND_ITEMS = [0x16, 0x06];     // GC sound, D-10 sound
  const SOUND_SETS = { 0x42: 'sound', 0x47: 'aes3', 0x48: 'wave' };
  const PICTURE_SETS = [0x27, 0x28, 0x51];
  const TIMECODE_SET = 0x14;
  const HEADER_BYTES = 25;              // 16 byte key + toi da 9 byte BER length

  function berLength(b, o) {
    const first = b[o];
    if (first < 0x80) return { len: first, size: 1 };
    const n = first & 0x7f;
    let len = 0;
    for (let i = 1; i <= n; i++) len = len * 256 + b[o + i];
    return { len, size: 1 + n };
  }

  async function klvAt(reader, pos) {
    const h = await reader.read(pos, HEADER_BYTES);
    if (h.length < 17 || !match(h, 0, SMPTE)) return null;
    const l = berLength(h, 16);
    return { key: h.subarray(0, 16), value: pos + 16 + l.size, len: l.len, end: pos + 16 + l.size + l.len };
  }

  function localSet(b) {
    const tags = {};
    for (let p = 0; p + 4 <= b.length; ) {
      const tag = u16(b, p), len = u16(b, p + 2);
      tags[tag] = b.subarray(p + 4, p + 4 + len);
      p += 4 + len;
    }
    return tags;
  }

  // ---------- MPEG-2 video elementary stream ----------
  function parseMpeg2(b) {
    let p = 0;
    const bits = (start, offset, n) => {
      let v = 0;
      for (let i = offset; i < offset + n; i++) v = v * 2 + ((b[start + (i >> 3)] >> (7 - (i & 7))) & 1);
      return v;
    };
    const out = { sequence: false, extension: false, picture: false };
    const RATES = [0, 24000 / 1001, 24, 25, 30000 / 1001, 30, 50, 60000 / 1001, 60];
    let rateValue = 0;
    while (p + 12 < b.length) {
      if (b[p] !== 0 || b[p + 1] !== 0 || b[p + 2] !== 1) { p++; continue; }
      const code = b[p + 3], d = p + 4;
      if (code === 0xb3 && !out.sequence) {
        out.sequence = true;
        out.width = bits(d, 0, 12);
        out.height = bits(d, 12, 12);
        out.aspectCode = bits(d, 24, 4);
        out.fps = RATES[bits(d, 28, 4)] || null;
        rateValue = bits(d, 32, 18);
        out.declaredBitrate = rateValue * 400;
      } else if (code === 0xb5 && out.sequence) {
        const id = b[d] >> 4;
        if (id === 1) {
          out.extension = true;
          out.profileLevel = bits(d, 4, 8);
          out.progressiveSequence = bits(d, 12, 1) === 1;
          out.chroma = bits(d, 13, 2);
          out.width += bits(d, 15, 2) << 12;
          out.height += bits(d, 17, 2) << 12;
          out.declaredBitrate = (bits(d, 19, 12) * 262144 + rateValue) * 400;
          const n = bits(d, 41, 2), m = bits(d, 43, 5);
          if (out.fps) out.fps = (out.fps * (n + 1)) / (m + 1);
        } else if (id === 8) {
          out.picture = true;
          out.pictureStructure = bits(d, 22, 2);
          out.topFieldFirst = bits(d, 24, 1) === 1;
          break;
        }
      }
      p += 4;
    }
    return out;
  }

  const PROFILES = { 1: 'High', 2: 'Spatially Scalable', 3: 'SNR Scalable', 4: 'Main', 5: 'Simple' };
  const LEVELS = { 4: 'High', 6: 'High 1440', 8: 'Main', 10: 'Low' };
  function profileName(pl) {
    if (pl === 0x82) return '4:2:2 @ High';
    if (pl === 0x85) return '4:2:2 @ Main';
    return `${PROFILES[(pl >> 4) & 7] || '?'} @ ${LEVELS[pl & 15] || '?'}`;
  }

  // ---------- header metadata ----------
  async function readHeader(reader) {
    const head = await reader.read(0, 65536 + 16);
    let start = -1;
    for (let i = 0; i + 16 <= head.length; i++) {
      if (head[i] === 0x06 && match(head, i, PARTITION) && head[i + 13] === 0x02) { start = i; break; }
    }
    if (start < 0) throw new Error('Không tìm thấy header partition: file không phải MXF hợp lệ');

    const info = { start, sounds: [], picture: {}, timecode: null, firstPicture: null, soundElement: null };
    let partitions = 0;
    let pos = start;
    for (let n = 0; n < 50000 && pos + 17 <= reader.size; n++) {
      const k = await klvAt(reader, pos);
      if (!k) break;
      if (match(k.key, 0, PARTITION)) {
        if (k.key[13] >= 2 && k.key[13] <= 4) partitions++;   // 02 header, 03 body, 04 footer; 05 la primer pack
      } else if (partitions === 1 && match(k.key, 0, METADATA_SET) && k.len < 1048576) {   // chi lay header partition
        const kind = k.key[14];
        if (SOUND_SETS[kind] || PICTURE_SETS.includes(kind) || kind === TIMECODE_SET) {
          const t = localSet(await reader.read(k.value, k.len));
          if (SOUND_SETS[kind]) {
            const rate = t[0x3d03] && rational(t[0x3d03]);
            info.sounds.push({
              kind: SOUND_SETS[kind],
              rate: rate ? Math.round(rate.num / rate.den) : null,
              channels: t[0x3d07] ? u32(t[0x3d07], 0) : null,
              bits: t[0x3d01] ? u32(t[0x3d01], 0) : null,
            });
          } else if (PICTURE_SETS.includes(kind)) {
            const v = info.picture;
            v.aspect = (t[0x320e] && rational(t[0x320e])) || v.aspect;
            v.editRate = (t[0x3001] && rational(t[0x3001])) || v.editRate;
            if (t[0x3002]) v.duration = i64(t[0x3002], 0);
          } else if (!info.timecode && t[0x1501] && t[0x1502]) {
            info.timecode = { start: i64(t[0x1501], 0), base: u16(t[0x1502], 0), drop: !!(t[0x1503] && t[0x1503][0]) };
          }
        }
      } else if (match(k.key, 0, ESSENCE)) {
        if (SOUND_ITEMS.includes(k.key[12]) && info.soundElement === null) info.soundElement = k.key[14];
        if (PICTURE_ITEMS.includes(k.key[12])) { info.firstPicture = { off: k.value, len: k.len }; break; }
      }
      pos = k.end;
    }
    if (info.firstPicture) {
      const es = await reader.read(info.firstPicture.off, Math.min(info.firstPicture.len, 2 * 1048576));
      info.mpeg = parseMpeg2(es);
    } else {
      info.mpeg = { sequence: false, extension: false, picture: false };
    }
    return info;
  }

  // ---------- quet toan file (cung luot voi MD5): tong byte video, so phan tu video, kieu audio ----------
  function createScanner(start) {
    let next = start;
    let carry = new Uint8Array(0);
    const stats = { videoBytes: 0, videoElements: 0, soundElement: null, broken: false };
    function feed(chunk, chunkStart) {
      if (stats.broken) return;
      let data = chunk, base = chunkStart;
      if (carry.length) {
        data = new Uint8Array(carry.length + chunk.length);
        data.set(carry); data.set(chunk, carry.length);
        base = chunkStart - carry.length;
        carry = new Uint8Array(0);
      }
      while (next >= base && next < base + data.length) {
        const p = next - base, have = data.length - p;
        if (have < 17 || (data[p + 16] >= 0x80 && have < 17 + (data[p + 16] & 0x7f))) { carry = data.slice(p); return; }
        if (!match(data, p, SMPTE)) { stats.broken = true; return; }
        const l = berLength(data, p + 16);
        if (match(data, p, ESSENCE)) {
          if (PICTURE_ITEMS.includes(data[p + 12])) { stats.videoElements++; stats.videoBytes += l.len; }
          else if (SOUND_ITEMS.includes(data[p + 12]) && stats.soundElement === null) stats.soundElement = data[p + 14];
        }
        next += 16 + l.size + l.len;
      }
    }
    return { feed, stats };
  }

  // ---------- doi chieu spec HD ----------
  function evaluate(info, stats, meta, md5, spec, helpers) {
    const items = [];
    const add = (param, expected, actual, status) => items.push({ n: items.length + 1, param, expected, actual, status });
    const judge = (ok) => (ok ? 'PASS' : 'FAIL');
    const NA = 'Không đọc được';
    const m = info.mpeg, v = info.picture;
    const isMpeg2 = m.sequence && m.extension;
    const codec = isMpeg2 ? 'mpeg2video' : m.sequence ? 'mpeg1video' : null;
    const fps = m.fps || (v.editRate ? v.editRate.num / v.editRate.den : null);
    const durationSec = v.duration > 0 && v.editRate ? (v.duration * v.editRate.den) / v.editRate.num
      : (stats.videoElements > 1 && fps ? stats.videoElements / fps : null);
    const bitrate = !stats.broken && stats.videoBytes && durationSec ? (stats.videoBytes * 8) / durationSec : null;

    let aspect = null;
    if (v.aspect) aspect = v.aspect.num / v.aspect.den;
    else if (m.aspectCode === 3) aspect = 16 / 9;
    else if (m.aspectCode === 2) aspect = 4 / 3;
    else if (m.aspectCode === 1 && m.height) aspect = m.width / m.height;
    const aspectTxt = !aspect ? NA : Math.abs(aspect - 16 / 9) < 0.01 ? '16:9' : Math.abs(aspect - 4 / 3) < 0.01 ? '4:3' : aspect.toFixed(3);

    const scan = isMpeg2 ? (m.progressiveSequence ? 'progressive' : 'interlaced') : null;
    let order = null;
    if (scan === 'interlaced' && m.picture) {
      order = m.pictureStructure === 3 ? (m.topFieldFirst ? 'tff' : 'bff') : m.pictureStructure === 1 ? 'tff' : 'bff';
    }
    const ORDER = { tff: 'Top (Upper) field first', bff: 'Bottom (Lower) field first' };
    const chroma = isMpeg2 ? { 1: '4:2:0', 2: '4:2:2', 3: '4:4:4' }[m.chroma] : null;
    const mbps = (n) => `${(n / 1e6).toFixed(2)} Mb/s`;

    const sounds = info.sounds;
    const soundType = stats.soundElement !== null ? stats.soundElement : info.soundElement;
    // byte 14 cua key phan tu am thanh: 05/06 = MPEG audio, 08-0A = A-law; con lai (BWF/AES3) la PCM
    const compressed = [0x05, 0x06, 0x08, 0x09, 0x0a].includes(soundType);
    const pcm = sounds.length > 0 && !compressed && sounds.every((s) => s.kind === 'wave' || s.kind === 'aes3');
    const channels = sounds.reduce((s, a) => s + (a.channels || 0), 0);
    const uniq = (key) => [...new Set(sounds.map((s) => s[key]).filter((x) => x))];
    const rates = uniq('rate'), depths = uniq('bits');

    add('File name', 'Display only', meta.name, 'INFO');
    add('File size', 'Display only', helpers.gib(meta.size), 'INFO');
    add('Container', spec.container, 'MXF', 'PASS');
    add('Video compression', 'MPEG-2', codec ? { mpeg2video: 'MPEG-2', mpeg1video: 'MPEG-1' }[codec] : 'Không phải MPEG-2',
      judge(spec.video_codecs.includes(codec)));
    add('Video profile / level', 'Display only', isMpeg2 ? profileName(m.profileLevel) : NA, 'INFO');
    add('Resolution', `${spec.width} × ${spec.height}`, m.sequence ? `${m.width} × ${m.height}` : NA,
      judge(m.width === spec.width && m.height === spec.height));
    add('Aspect ratio', spec.aspect, aspectTxt, judge(aspectTxt === spec.aspect));
    add('Frame rate', `${spec.fps.toFixed(3)} fps`, fps ? `${fps.toFixed(3)} fps` : NA, judge(!!fps && Math.abs(fps - spec.fps) < 0.005));
    add('Scan', 'Interlaced', scan || NA, judge(scan === spec.scan));
    add('Field order', ORDER[spec.field_order], order ? ORDER[order] : (scan === 'progressive' ? 'Không có (progressive)' : NA),
      judge(order === spec.field_order));
    add('Color sampling', spec.chroma.join(' hoặc '), chroma || NA, judge(spec.chroma.includes(chroma)));
    add('Video bitrate', `${spec.video_bitrate_min / 1e6}–${spec.video_bitrate_max / 1e6} Mb/s`,
      bitrate ? `${mbps(bitrate)} trung bình` + (m.declaredBitrate ? ` (khai báo ${mbps(m.declaredBitrate)})` : '') : NA,
      // du sai 0.5% cho sai so lam tron thoi luong / stuffing
      bitrate ? judge(bitrate >= spec.video_bitrate_min * 0.995 && bitrate <= spec.video_bitrate_max * 1.005) : 'INFO');
    add('Audio compression', 'Uncompressed (PCM)', !sounds.length ? 'Không có audio' : pcm ? 'PCM' : 'Nén', judge(pcm));
    add('Audio format', 'Stereo',
      sounds.length ? `${channels} kênh (${sounds.length} track: ${sounds.map((s) => s.channels || '?').join(' + ')})` : 'Không có audio',
      judge(channels === spec.audio_channels));
    add('Audio sample rate', `${spec.audio_rate / 1000} kHz`, rates.length ? rates.map((r) => `${r} Hz`).join(', ') : NA,
      judge(rates.length === 1 && rates[0] === spec.audio_rate));
    add('Audio bit depth', `${spec.audio_bits.join(' / ')}-bit`, depths.length ? depths.map((d) => `${d}-bit`).join(', ') : NA,
      judge(depths.length > 0 && depths.every((d) => spec.audio_bits.includes(d))));
    add('Duration', 'Display only', durationSec ? `${durationSec.toFixed(3)} s` : NA, 'INFO');
    const tc = info.timecode;
    add('Start timecode', 'Display only', tc ? helpers.tc(tc.start, tc.base, tc.drop) : 'Không có timecode trong file', 'INFO');
    add('File MD5', 'Tính từ file gốc', md5 || 'Not checked', 'INFO');
    return { result: items.some((i) => i.status === 'FAIL') ? 'FAIL' : 'PASS', items, md5, name: meta.name, size: meta.size };
  }

  const api = { readHeader, createScanner, parseMpeg2, evaluate };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.QCMXF = api;
})(typeof self !== 'undefined' ? self : globalThis);
