/* DeskTranslate Mobile (Android & iOS) — Hanzi readings, sourced dictionaries, IndexedDB DB, selective cleanup & export */
(() => {
  'use strict';

  const SOURCE_LANGS = [
    ['auto', '自动检测 (Auto)'],
    ['zh-CN', '简体中文'],
    ['zh-TW', '繁体中文'],
    ['en', '英语 (English)'],
    ['ja', '日语 (日本語)'],
    ['ko', '韩语 (한국어)'],
    ['de', '德语 (Deutsch)'],
    ['fr', '法语 (Français)'],
    ['es', '西班牙语 (Español)'],
    ['ru', '俄语 (Русский)'],
    ['el', '希腊语 (Ελληνικά)'],
    ['ar', '阿拉伯语'],
    ['la', '拉丁语 (Latina)'],
    ['lzh', '古汉语 / 文言文'],
    ['grc', '古希腊语'],
    ['sa', '梵语 (Sanskrit)'],
  ];

  const TARGET_LANGS = [
    ['auto', '智能互译 (中↔英)'],
    ['zh-CN', '简体中文'],
    ['zh-TW', '繁体中文'],
    ['en', '英语 (English)'],
    ['ja', '日语 (日本語)'],
    ['ko', '韩语 (한국어)'],
    ['de', '德语 (Deutsch)'],
    ['fr', '法语 (Français)'],
    ['es', '西班牙语 (Español)'],
    ['ru', '俄语 (Русский)'],
  ];

  const CJK_WORD_RE = /^[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]{1,4}$/;
  const EN_WORD_RE = /^[A-Za-z]+(?:[-'][A-Za-z]+)*$/;

  const state = {
    theme: localStorage.getItem('dt_theme') || 'light',
    provider: localStorage.getItem('dt_provider') || 'google',
    llmUrl: localStorage.getItem('dt_llm_url') || 'https://api.deepseek.com/v1',
    llmModel: localStorage.getItem('dt_llm_model') || 'deepseek-chat',
    llmKey: localStorage.getItem('dt_llm_key') || '',
    lastResult: null,
    dbTab: 'all',
    dbLangCategory: 'all',
    dbRecords: [],
    checkedKeys: new Set(),
    audioPlayer: null,
  };

  const LANG_CATEGORY_META = [
    ['en', '英语'],
    ['zh', '中文 / 汉字'],
    ['ja', '日语'],
    ['ko', '韩语'],
    ['de', '德语'],
    ['fr', '法语'],
    ['es', '西班牙语'],
    ['ru', '俄语'],
    ['el', '希腊语'],
    ['ar', '阿拉伯语'],
    ['it', '意大利语'],
    ['pt', '葡萄牙语'],
    ['ancient', '古文字 / 古典语'],
    ['minority', '小语种'],
    ['other', '其他语种'],
  ];
  const LANG_CATEGORY_LABELS = Object.fromEntries(LANG_CATEGORY_META);
  const LANG_CATEGORY_RANK = Object.fromEntries(LANG_CATEGORY_META.map(([id], idx) => [id, idx]));
  const ANCIENT_CODES = new Set(['lzh', 'la', 'grc', 'sa', 'pi', 'egy', 'sux', 'akk', 'txg', 'zkt', 'mnc', 'non', 'ang', 'got']);

  function classifyLangCategory(detectedLang, sourceText = '', isAncient = false) {
    if (isAncient) return ['ancient', LANG_CATEGORY_LABELS.ancient];
    const raw = String(detectedLang || '').trim();
    const low = raw.toLowerCase().replace(/_/g, '-');
    if (!raw || low === 'auto') {
      if (sourceText.trim()) {
        const g = guessLang(sourceText.trim());
        if (g && g !== 'auto') return classifyLangCategory(g, '', false);
      }
      return ['other', LANG_CATEGORY_LABELS.other];
    }
    if (ANCIENT_CODES.has(low) || /古|文言|拉丁|梵语|latin|classical|ancient|sanskrit/i.test(raw)) {
      return ['ancient', LANG_CATEGORY_LABELS.ancient];
    }
    if (low === 'zh' || low.startsWith('zh-') || /中文|汉语|漢語|简体|繁体|chinese|mandarin/i.test(raw)) {
      return ['zh', LANG_CATEGORY_LABELS.zh];
    }
    if (low === 'en' || low.startsWith('en-') || /英语|english/i.test(raw)) return ['en', LANG_CATEGORY_LABELS.en];
    if (['ja', 'jp', 'jpn'].includes(low) || low.startsWith('ja-') || /日语|日本語|japanese/i.test(raw)) return ['ja', LANG_CATEGORY_LABELS.ja];
    if (['ko', 'kr', 'kor'].includes(low) || low.startsWith('ko-') || /韩语|朝鲜语|korean/i.test(raw)) return ['ko', LANG_CATEGORY_LABELS.ko];
    if (['de', 'deu', 'ger'].includes(low) || low.startsWith('de-') || /德语|deutsch|german/i.test(raw)) return ['de', LANG_CATEGORY_LABELS.de];
    if (['fr', 'fra', 'fre'].includes(low) || low.startsWith('fr-') || /法语|français|french/i.test(raw)) return ['fr', LANG_CATEGORY_LABELS.fr];
    if (['es', 'spa'].includes(low) || low.startsWith('es-') || /西班牙语|español|spanish/i.test(raw)) return ['es', LANG_CATEGORY_LABELS.es];
    if (['ru', 'rus'].includes(low) || low.startsWith('ru-') || /俄语|russian/i.test(raw)) return ['ru', LANG_CATEGORY_LABELS.ru];
    if (['el', 'ell'].includes(low) || /希腊语|greek/i.test(raw)) return ['el', LANG_CATEGORY_LABELS.el];
    if (['ar', 'ara'].includes(low) || low.startsWith('ar-') || /阿拉伯语|arabic/i.test(raw)) return ['ar', LANG_CATEGORY_LABELS.ar];
    if (['it', 'ita'].includes(low) || low.startsWith('it-') || /意大利语|italian/i.test(raw)) return ['it', LANG_CATEGORY_LABELS.it];
    if (['pt', 'por'].includes(low) || low.startsWith('pt-') || /葡萄牙语|portuguese/i.test(raw)) return ['pt', LANG_CATEGORY_LABELS.pt];
    return ['other', LANG_CATEGORY_LABELS.other];
  }

  // ── Native Capacitor HTTP helper (falls back to fetch in browser preview) ──
  async function httpJson(url, options = {}) {
    const capHttp = window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.CapacitorHttp;
    if (capHttp) {
      const method = (options.method || 'GET').toUpperCase();
      const resp = await capHttp.request({
        url,
        method,
        headers: options.headers || {},
        data: options.body ? JSON.parse(options.body) : undefined,
        connectTimeout: 8000,
        readTimeout: 10000,
      });
      if (resp.status >= 200 && resp.status < 300) {
        return typeof resp.data === 'string' ? JSON.parse(resp.data) : resp.data;
      }
      throw new Error(`HTTP ${resp.status}`);
    }
    const resp = await fetch(url, options);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.json();
  }

  // ── IndexedDB Persistent Query Database ────────────────────────────────────
  const DB_NAME = 'DeskTranslateDB';
  const STORE_NAME = 'query_history';

  function openDb() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, { keyPath: 'normKey' });
          store.createIndex('timestamp', 'timestamp', { unique: false });
          store.createIndex('starred', 'starred', { unique: false });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }

  const dbApi = {
    async upsert(record) {
      const normKey = record.source_text.trim().toLowerCase();
      if (!normKey) return;
      const db = await openDb();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        const store = tx.objectStore(STORE_NAME);
        const getReq = store.get(normKey);
        getReq.onsuccess = () => {
          const existing = getReq.result;
          const now = Date.now();
          const merged = {
            normKey,
            source_text: record.source_text.trim(),
            translated_text: record.translated_text || '',
            phonetic: record.phonetic || '',
            detected_lang: record.detected_lang || '',
            target_lang: record.target_lang || '',
            provider_name: record.provider_name || '',
            is_word: Boolean(record.is_word),
            starred: Boolean(existing ? existing.starred || record.starred : record.starred),
            query_count: existing ? (existing.query_count || 1) + 1 : 1,
            first_queried_at: existing ? existing.first_queried_at : now,
            timestamp: now,
            sources: record.sources || (existing ? existing.sources : ''),
            definitions: (record.definitions && record.definitions.length)
              ? record.definitions
              : (existing ? existing.definitions || [] : []),
          };
          store.put(merged);
        };
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
    },

    async getAll() {
      const db = await openDb();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).getAll();
        req.onsuccess = () => {
          const list = (req.result || []).sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));
          resolve(list);
        };
        req.onerror = () => reject(req.error);
      });
    },

    async toggleStar(sourceText) {
      const normKey = sourceText.trim().toLowerCase();
      const db = await openDb();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        const store = tx.objectStore(STORE_NAME);
        const req = store.get(normKey);
        let nextState = false;
        req.onsuccess = () => {
          if (req.result) {
            req.result.starred = !req.result.starred;
            nextState = req.result.starred;
            store.put(req.result);
          }
        };
        tx.oncomplete = () => resolve(nextState);
        tx.onerror = () => reject(tx.error);
      });
    },

    async isStarred(sourceText) {
      const normKey = sourceText.trim().toLowerCase();
      if (!normKey) return false;
      const db = await openDb();
      return new Promise((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).get(normKey);
        req.onsuccess = () => resolve(Boolean(req.result && req.result.starred));
        req.onerror = () => resolve(false);
      });
    },

    async deleteMany(keys) {
      if (!keys.length) return 0;
      const db = await openDb();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        const store = tx.objectStore(STORE_NAME);
        keys.forEach((k) => store.delete(k));
        tx.oncomplete = () => resolve(keys.length);
        tx.onerror = () => reject(tx.error);
      });
    },

    async clearUnstarred() {
      const all = await this.getAll();
      const keys = all.filter((r) => !r.starred).map((r) => r.normKey);
      return this.deleteMany(keys);
    },

    async clearAll() {
      const db = await openDb();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).clear();
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
    },
  };

  // ── Language & Word Helpers ────────────────────────────────────────────────
  function isHanziWord(text) {
    return CJK_WORD_RE.test(text.trim());
  }

  function isEnglishWord(text) {
    const t = text.trim();
    return EN_WORD_RE.test(t) && t.length <= 40;
  }

  function isSingleWord(text) {
    const t = text.trim();
    if (!t || /\s/.test(t)) return false;
    if (isHanziWord(t)) return true;
    return t.length <= 36 && !/[.?!。？！,，;；:：()（）\[\]]/.test(t);
  }

  function guessLang(text) {
    if (/[\u3040-\u30ff]/.test(text)) return 'ja';
    if (/[\uac00-\ud7af]/.test(text)) return 'ko';
    if (/[\u0400-\u04ff]/.test(text)) return 'ru';
    if (/[\u0370-\u03ff]/.test(text)) return 'el';
    if (/[\u3400-\u4dbf\u4e00-\u9fff]/.test(text)) return 'zh-CN';
    return 'en';
  }

  function resolveTarget(text, configuredTarget, sourceLang) {
    if (configuredTarget !== 'auto') return configuredTarget;
    if (sourceLang === 'lzh') return 'zh-CN';
    const guessed = sourceLang === 'auto' ? guessLang(text) : sourceLang;
    return guessed === 'zh-CN' || guessed === 'zh-TW' ? 'en' : 'zh-CN';
  }

  function stripTags(s) {
    return String(s || '').replace(/<[^>]+>/g, '').trim();
  }

  function esc(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ── Translation & Multi-Source Dictionary Clients ──────────────────────────
  async function translateGoogle(text, sl, tl) {
    const url = `https://translate.googleapis.com/translate_a/single?client=gtx&sl=${encodeURIComponent(sl)}&tl=${encodeURIComponent(tl)}&dt=t&dt=bd&dt=rm&dj=1&q=${encodeURIComponent(text)}`;
    const data = await httpJson(url);
    const sentences = data.sentences || [];
    const translated = sentences.map((s) => s.trans || '').join('').trim();
    let phonetic = '';
    for (const s of sentences) {
      if (s.src_translit) { phonetic = s.src_translit; break; }
    }
    const entries = [];
    for (const d of (data.dict || [])) {
      const terms = (d.terms || []).slice(0, 8);
      if (terms.length) {
        entries.push({
          pos: d.pos || '',
          definitions: [terms.join(', ')],
          examples: [],
          source: 'Google 词典',
          source_url: '',
        });
      }
    }
    return {
      translated_text: translated,
      detected_lang: data.src || sl,
      phonetic,
      provider_name: 'Google 翻译',
      word_entries: entries,
    };
  }

  async function translateMyMemory(text, sl, tl) {
    const pair = `${sl === 'auto' ? guessLang(text) : sl}|${tl}`;
    const url = `https://api.mymemory.translated.net/get?q=${encodeURIComponent(text)}&langpair=${encodeURIComponent(pair)}`;
    const data = await httpJson(url);
    return {
      translated_text: (data.responseData && data.responseData.translatedText) || '',
      detected_lang: sl === 'auto' ? guessLang(text) : sl,
      phonetic: '',
      provider_name: 'MyMemory 翻译',
      word_entries: [],
    };
  }

  async function translateLLM(text, sl, tl) {
    if (!state.llmKey.trim()) {
      throw new Error('请先在「设置」中填写大模型 API Key');
    }
    const endpoint = `${state.llmUrl.replace(/\/$/, '')}/chat/completions`;
    const body = JSON.stringify({
      model: state.llmModel,
      temperature: 0.2,
      messages: [
        {
          role: 'system',
          content: '你是多语种与汉字词典翻译专家。严格返回 JSON：{"translated_text":"","detected_lang":"","phonetic":"","reading_guide":"","word_entries":[{"pos":"","definitions":[],"source":""}]}。查询汉字时给出完整拼音（含多音字）与规范释义。',
        },
        { role: 'user', content: `源语言:${sl} 目标语言:${tl}\n文本:\n${text}` },
      ],
    });
    const data = await httpJson(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${state.llmKey.trim()}`,
      },
      body,
    });
    const raw = (((data.choices || [])[0] || {}).message || {}).content || '';
    let parsed = {};
    try {
      const m = raw.match(/\{[\s\S]*\}/);
      parsed = JSON.parse(m ? m[0] : raw);
    } catch {
      parsed = { translated_text: raw.trim() };
    }
    const entries = (parsed.word_entries || []).map((e) => ({
      pos: e.pos || '',
      definitions: Array.isArray(e.definitions) ? e.definitions : [],
      examples: [],
      source: e.source ? `大模型 (${state.llmModel} · 参考 ${e.source})` : `大模型 (${state.llmModel})`,
      source_url: '',
    }));
    return {
      translated_text: parsed.translated_text || raw.trim(),
      detected_lang: parsed.detected_lang || sl,
      phonetic: parsed.phonetic || '',
      reading_guide: parsed.reading_guide || '',
      reading_guide_source: `大模型 (${state.llmModel})`,
      provider_name: `大模型 · ${state.llmModel}`,
      word_entries: entries,
    };
  }

  async function lookupYoudao(word, langHint) {
    const leMap = { ja: 'jap', ko: 'ko', fr: 'fr', de: 'de', es: 'es', ru: 'ru', en: 'en' };
    const le = leMap[langHint] || '';
    const qs = new URLSearchParams({ doctype: 'json', jsonversion: '4', q: word });
    if (le) qs.set('le', le);
    const data = await httpJson(`https://dict.youdao.com/jsonapi_s?${qs.toString()}`);
    const isZh = ['zh-CN', 'zh-TW', 'zh', 'lzh'].includes(langHint) || (!langHint && isHanziWord(word));
    const pageLang = le === 'jap' ? 'ja' : (le || 'en');
    const url = `https://dict.youdao.com/result?word=${encodeURIComponent(word)}&lang=${pageLang}`;
    const phonetics = [];
    const audios = [];
    const entries = [];
    let readingGuide = '';
    let readingGuideSource = '';

    const matchesQuery = (cand) => !cand || cand.trim().toLowerCase() === word.trim().toLowerCase();

    // 1. newhh: 《现代汉语规范词典》
    if (data.newhh && Array.isArray(data.newhh.dataList) && data.newhh.dataList.length) {
      const rawSrc = ((data.newhh.source && data.newhh.source.name) || '《现代汉语规范词典》').trim();
      const hhSrc = rawSrc.includes('有道') ? rawSrc : `${rawSrc}（有道词典）`;
      const pinyins = [];
      const variants = [];
      const notes = [];
      for (const item of data.newhh.dataList) {
        if (item.pinyin && !pinyins.includes(item.pinyin)) pinyins.push(item.pinyin);
        for (const v of (item.variant || [])) {
          if (v && v !== word && !variants.includes(v)) variants.push(v);
        }
        const nt = stripTags(item.note || '');
        if (nt && !notes.includes(nt)) notes.push(nt);
      }
      if (pinyins.length) phonetics.push(['汉语拼音', pinyins.join(' / ')]);
      const gParts = [];
      if (variants.length) gParts.push(`繁体/异体：${variants.join(' / ')}`);
      if (notes.length) gParts.push(notes[0]);
      if (gParts.length) { readingGuide = gParts.join('；'); readingGuideSource = hhSrc; }

      const multi = data.newhh.dataList.length > 1;
      for (const item of data.newhh.dataList.slice(0, 4)) {
        for (const s of (item.sense || []).slice(0, multi ? 3 : 5)) {
          const defs = (s.def || []).map(stripTags).filter(Boolean);
          if (!defs.length) continue;
          const posParts = [];
          if (multi && item.pinyin) posParts.push(item.pinyin);
          if (s.cat || item.cat) posParts.push(s.cat || item.cat);
          if (s.style || item.style) posParts.push((s.style || item.style) === '文' ? '书面' : (s.style || item.style));
          const exs = (s.examples || []).slice(0, 3).map(stripTags).filter(Boolean);
          entries.push({
            pos: posParts.join(' · ') || '释义',
            definitions: defs,
            examples: exs.length ? [exs.join(' · ')] : [],
            source: hhSrc,
            source_url: url,
          });
        }
      }
    }

    // 2. simple.word (guarded against Youdao random English fallback)
    if (data.simple && matchesQuery(data.simple.query) && Array.isArray(data.simple.word) && data.simple.word[0]) {
      const sw = data.simple.word[0];
      if (matchesQuery(sw['return-phrase'])) {
        if (!isZh) {
          if (sw.usphone) {
            phonetics.push(['美式 IPA', `/${sw.usphone.replace(/^\/|\/$/g, '')}/`]);
            audios.push(['美式发音', `https://dict.youdao.com/dictvoice?audio=${encodeURIComponent(word)}&type=2`]);
          }
          if (sw.ukphone) {
            phonetics.push(['英式 IPA', `/${sw.ukphone.replace(/^\/|\/$/g, '')}/`]);
            audios.push(['英式发音', `https://dict.youdao.com/dictvoice?audio=${encodeURIComponent(word)}&type=1`]);
          }
        }
        if (sw.phone && (isZh || (!sw.usphone && !sw.ukphone))) {
          phonetics.push([isZh ? '汉语拼音' : '音标', isZh ? sw.phone : `/${sw.phone.replace(/^\/|\/$/g, '')}/`]);
        }
      }
    }

    // 3. ec (English-Chinese)
    if (!isZh && data.ec && data.ec.word) {
      const wObj = Array.isArray(data.ec.word) ? data.ec.word[0] : data.ec.word;
      if (wObj && matchesQuery(wObj['return-phrase'])) {
        const src = (data.ec.source && data.ec.source.name) || '有道词典';
        for (const tr of (wObj.trs || [])) {
          if (tr.tran) entries.push({ pos: tr.pos || '', definitions: [tr.tran], examples: [], source: src, source_url: url });
        }
      }
    }

    // 4. newjc (Japanese)
    if (data.newjc && data.newjc.word) {
      const jw = data.newjc.word;
      const src = (jw.source && jw.source.name) || '有道日汉词典';
      if (jw.head && jw.head.pjm) phonetics.push(['日语假名', `${jw.head.pjm}${jw.head.tone || ''}`]);
      if (jw.head && jw.head.rs) phonetics.push(['日语罗马音', jw.head.rs]);
      for (const s of (jw.sense || []).slice(0, 4)) {
        const defs = (s.phrList || []).slice(0, 3).map((p) => stripTags(p.jmsy || '')).filter(Boolean);
        if (defs.length) entries.push({ pos: s.cx || '', definitions: defs, examples: [], source: src, source_url: url });
      }
    }

    // 5. kc / fc (Korean / French)
    for (const [k, fallback] of [['kc', '现代韩中中韩词典'], ['fc', '现代法汉汉法词典']]) {
      const sec = data[k];
      if (!sec || !sec.word) continue;
      const src = (sec.source && sec.source.name) || fallback;
      const list = Array.isArray(sec.word) ? sec.word : [sec.word];
      for (const wObj of list.slice(0, 2)) {
        for (const grp of (wObj.trs || []).slice(0, 4)) {
          const defs = [];
          for (const ti of (grp.tr || []).slice(0, 4)) {
            const arr = (ti.l && ti.l.i) ? (Array.isArray(ti.l.i) ? ti.l.i : [ti.l.i]) : [];
            arr.forEach((d) => { const c = stripTags(d); if (c && !defs.includes(c)) defs.push(c); });
          }
          if (defs.length) entries.push({ pos: grp.pos || '', definitions: defs, examples: [], source: src, source_url: url });
        }
      }
    }

    // 6. multle (German / Spanish / Russian)
    if (data.multle && data.multle.word) {
      const list = Array.isArray(data.multle.word) ? data.multle.word : [data.multle.word];
      for (const wObj of list.slice(0, 2)) {
        for (const grp of (wObj.trs || []).slice(0, 4)) {
          const defs = [];
          for (const ti of (grp.tr || []).slice(0, 3)) {
            const arr = (ti.l && ti.l.i) ? (Array.isArray(ti.l.i) ? ti.l.i : [ti.l.i]) : [];
            arr.forEach((d) => { const c = stripTags(d); if (c && !defs.includes(c)) defs.push(c); });
          }
          if (defs.length) entries.push({ pos: '释义', definitions: defs, examples: [], source: '有道多语词典', source_url: url });
        }
      }
    }

    return { phonetics, audios, entries, readingGuide, readingGuideSource };
  }

  async function lookupFreeDict(word) {
    const data = await httpJson(`https://api.dictionaryapi.dev/api/v2/entries/en/${encodeURIComponent(word)}`);
    if (!Array.isArray(data) || !data[0]) return null;
    const item = data[0];
    const srcUrl = (item.sourceUrls && item.sourceUrls[0]) || '';
    const srcLabel = srcUrl.includes('wiktionary.org') ? 'Free Dictionary API (Wiktionary)' : 'Free Dictionary API';
    const entries = [];
    for (const m of (item.meanings || []).slice(0, 3)) {
      const defs = (m.definitions || []).slice(0, 2).map((d) => d.definition).filter(Boolean);
      const exs = (m.definitions || []).map((d) => d.example).filter(Boolean).slice(0, 1);
      if (defs.length) {
        entries.push({ pos: m.partOfSpeech || '', definitions: defs, examples: exs, source: srcLabel, source_url: srcUrl });
      }
    }
    return { entries };
  }

  async function lookupZhWiktionary(word) {
    const url = `https://zh.wiktionary.org/w/api.php?action=parse&page=${encodeURIComponent(word)}&prop=text&redirects=1&variant=zh-cn&format=json&origin=*`;
    const data = await httpJson(url);
    const htmlStr = (((data.parse || {}).text || {})['*']) || '';
    if (!htmlStr) return null;
    const doc = new DOMParser().parseFromString(htmlStr, 'text/html');
    const phonetics = [];
    const pyEls = doc.querySelectorAll('.pinyin-ts-form-of .Latn');
    const pys = [];
    pyEls.forEach((el) => {
      const t = (el.textContent || '').trim();
      if (t && !/\d$/.test(t) && !pys.includes(t) && pys.length < 4) pys.push(t);
    });
    if (pys.length) phonetics.push(['汉语拼音', pys.join(' / ')]);
    const bopos = [];
    doc.querySelectorAll('.Bopo').forEach((el) => {
      const t = (el.textContent || '').trim();
      if (t && t.length <= 12 && !bopos.includes(t) && bopos.length < 3) bopos.push(t);
    });
    if (bopos.length) phonetics.push(['注音', bopos.join(' / ')]);

    const entries = [];
    const ols = doc.querySelectorAll('ol');
    for (const ol of Array.from(ols).slice(0, 2)) {
      const defs = [];
      for (const li of Array.from(ol.children).filter((c) => c.tagName === 'LI').slice(0, 3)) {
        const clone = li.cloneNode(true);
        clone.querySelectorAll('dl, ul, ol, table, blockquote, .h-usage-example, .nyms, sup').forEach((n) => n.remove());
        const txt = (clone.textContent || '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length >= 2 && !txt.startsWith('康熙部首') && !defs.includes(txt)) {
          defs.push(txt.slice(0, 150));
        }
      }
      if (defs.length) {
        entries.push({
          pos: '释义',
          definitions: defs,
          examples: [],
          source: '中文维基词典 (zh.wiktionary.org)',
          source_url: `https://zh.wiktionary.org/wiki/${encodeURIComponent(word)}`,
        });
      }
    }
    return { phonetics, entries };
  }

  // ── Audio Playback (Youdao / SpeechSynthesis) ──────────────────────────────
  function speak(text, langCode, audioUrl) {
    if (audioUrl) {
      try {
        if (state.audioPlayer) state.audioPlayer.pause();
        state.audioPlayer = new Audio(audioUrl);
        state.audioPlayer.play().catch(() => speakFallback(text, langCode));
        return;
      } catch { /* fallback */ }
    }
    speakFallback(text, langCode);
  }

  function speakFallback(text, langCode) {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = langCode || 'zh-CN';
      window.speechSynthesis.speak(u);
    }
  }

  // ── Export Helpers (Capacitor Share + Browser Blob Fallback) ───────────────
  function buildExport(records, fmt) {
    if (fmt === 'md') {
      const lines = [`# DeskTranslate 查词导出（共 ${records.length} 条）`, ''];
      const groups = new Map();
      for (const r of records) {
        const [cid] = classifyLangCategory(r.detected_lang, r.source_text, r.is_ancient);
        if (!groups.has(cid)) groups.set(cid, []);
        groups.get(cid).push(r);
      }
      const orderedCids = [...groups.keys()].sort(
        (a, b) => groups.get(b).length - groups.get(a).length || (LANG_CATEGORY_RANK[a] ?? 99) - (LANG_CATEGORY_RANK[b] ?? 99)
      );
      for (const cid of orderedCids) {
        const bucket = groups.get(cid);
        lines.push(`## ${LANG_CATEGORY_LABELS[cid] || '其他语种'}（${bucket.length} 条）`, '');
        for (const r of bucket) {
          const star = r.starred ? '★ ' : '';
          const ph = r.phonetic ? ` \`${r.phonetic}\`` : '';
          const src = r.sources ? ` · 来源：${r.sources}` : '';
          lines.push(`- ${star}**${r.source_text}**${ph}：${r.translated_text}${src}`);
          for (const d of (r.definitions || []).slice(0, 3)) {
            const defs = (d.definitions || []).join('；');
            if (defs) lines.push(`  - ${d.pos ? `\`${d.pos}\` ` : ''}${defs}${d.source ? ` _[${d.source}]_` : ''}`);
          }
        }
        lines.push('');
      }
      return { name: 'desk_translate_words.md', mime: 'text/markdown;charset=utf-8', content: lines.join('\n').trimEnd() + '\n' };
    }
    if (fmt === 'csv') {
      const csvEsc = (v) => `"${String(v || '').replace(/"/g, '""')}"`;
      const rows = [['原文', '语言分类', '读音/音标', '译文', '词典来源', '源语言', '目标语言', '收藏', '次数', '时间'].map(csvEsc).join(',')];
      for (const r of records) {
        const [, catLabel] = classifyLangCategory(r.detected_lang, r.source_text, r.is_ancient);
        rows.push([
          r.source_text, catLabel, r.phonetic, r.translated_text, r.sources, r.detected_lang, r.target_lang,
          r.starred ? '★' : '', r.query_count || 1, new Date(r.timestamp || Date.now()).toLocaleString(),
        ].map(csvEsc).join(','));
      }
      return { name: 'desk_translate_words.csv', mime: 'text/csv;charset=utf-8', content: '\ufeff' + rows.join('\n') + '\n' };
    }
    return {
      name: 'desk_translate_words.json',
      mime: 'application/json;charset=utf-8',
      content: JSON.stringify({ exported_at: new Date().toISOString(), count: records.length, records }, null, 2) + '\n',
    };
  }

  async function triggerExport(records, fmt) {
    if (!records.length) { showToast('没有可导出的记录'); return; }
    const file = buildExport(records, fmt);
    const fs = window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Filesystem;
    const share = window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Share;
    if (fs && share) {
      try {
        const res = await fs.writeFile({
          path: file.name,
          data: file.content,
          directory: 'CACHE',
          encoding: 'utf8',
        });
        await share.share({ title: 'DeskTranslate 词库导出', url: res.uri });
        showToast(`已导出 ${records.length} 条记录`);
        return;
      } catch (err) {
        console.warn('Native export failed, falling back to blob:', err);
      }
    }
    const blob = new Blob([file.content], { type: file.mime });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = file.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    showToast(`已导出 ${records.length} 条记录 (${file.name})`);
  }

  // ── UI Rendering & Event Wiring ────────────────────────────────────────────
  const $ = (id) => document.getElementById(id);

  let toastTimer = null;
  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 2000);
  }

  function applyTheme(theme) {
    state.theme = theme;
    localStorage.setItem('dt_theme', theme);
    document.body.setAttribute('data-theme', theme);
    $('theme-light-btn').classList.toggle('active', theme === 'light');
    $('theme-dark-btn').classList.toggle('active', theme === 'dark');
  }

  function switchView(viewName) {
    document.querySelectorAll('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === viewName));
    $('view-translate').classList.toggle('active', viewName === 'translate');
    $('view-db').classList.toggle('active', viewName === 'db' || viewName === 'vocab');
    $('view-settings').classList.toggle('active', viewName === 'settings');
    if (viewName === 'vocab') {
      setDbTab('starred');
    } else if (viewName === 'db') {
      setDbTab('all');
    }
  }

  async function doTranslate() {
    const text = $('source-input').value.trim();
    if (!text) { showToast('请输入需要查询或翻译的内容'); return; }
    const sl = $('source-lang').value;
    const tl = resolveTarget(text, $('target-lang').value, sl);
    const provider = $('provider-select').value;
    const single = isSingleWord(text);
    const langHint = sl === 'auto' ? guessLang(text) : sl;
    const isZh = ['zh-CN', 'zh-TW', 'lzh'].includes(langHint) || (sl === 'auto' && isHanziWord(text));

    $('status-chip').textContent = '查询中...';
    $('result-box').innerHTML = '<p class="placeholder">⏳ 正在请求翻译引擎与多源词典...</p>';

    try {
      const mainPromise = provider === 'llm'
        ? translateLLM(text, sl, tl)
        : (provider === 'mymemory' ? translateMyMemory(text, sl, tl) : translateGoogle(text, sl, tl));
      const ydPromise = single ? lookupYoudao(text, langHint).catch(() => null) : Promise.resolve(null);
      const zhWiktPromise = (single && (isZh || tl === 'zh-CN')) ? lookupZhWiktionary(text).catch(() => null) : Promise.resolve(null);
      const freeDictPromise = (single && isEnglishWord(text) && (sl === 'auto' || sl === 'en'))
        ? lookupFreeDict(text).catch(() => null)
        : Promise.resolve(null);

      const [mainRes, yd, zhWikt, freeDict] = await Promise.all([mainPromise, ydPromise, zhWiktPromise, freeDictPromise]);

      const resolvedSrc = sl === 'auto' ? (mainRes.detected_lang || langHint) : sl;
      const phonetics = [];
      const addPh = (lbl, val) => {
        const norm = val.replace(/\s+/g, '').toLowerCase();
        if (val && !phonetics.some(([l, v]) => v.replace(/\s+/g, '').toLowerCase() === norm || (lbl === '汉语拼音' && l === '汉语拼音' && v.split('/').map((x) => x.trim().toLowerCase()).includes(norm)))) {
          phonetics.push([lbl, val]);
        }
      };

      const audios = [];
      if (yd) {
        yd.phonetics.forEach(([l, v]) => addPh(l, v));
        audios.push(...yd.audios);
      }
      if (zhWikt) zhWikt.phonetics.forEach(([l, v]) => addPh(l, v));

      const primaryPhonetic = (isZh && phonetics.find(([l]) => l === '汉语拼音')?.[1])
        || (resolvedSrc === 'ja' && phonetics.find(([l]) => l === '日语假名')?.[1])
        || mainRes.phonetic
        || (phonetics[0] ? phonetics[0][1] : '');

      const allEntries = [];
      if (provider === 'llm') allEntries.push(...(mainRes.word_entries || []));
      if (yd && yd.entries) allEntries.push(...yd.entries);
      if (zhWikt && zhWikt.entries) allEntries.push(...zhWikt.entries);
      if (provider !== 'llm') allEntries.push(...(mainRes.word_entries || []));
      if (freeDict && freeDict.entries && (resolvedSrc === 'en' || resolvedSrc === 'auto')) {
        allEntries.push(...freeDict.entries);
      }

      const uniqueSources = [...new Set(allEntries.map((e) => e.source).filter(Boolean))];
      const result = {
        source_text: text,
        translated_text: mainRes.translated_text,
        detected_lang: resolvedSrc,
        target_lang: tl,
        provider_name: mainRes.provider_name,
        is_word: single,
        is_hanzi: isHanziWord(text) && !['ja', 'ko'].includes(resolvedSrc),
        phonetic: primaryPhonetic,
        phonetics,
        audios,
        reading_guide: mainRes.reading_guide || (yd ? yd.readingGuide : ''),
        reading_guide_source: mainRes.reading_guide_source || (yd ? yd.readingGuideSource : ''),
        entries: allEntries,
        sources: uniqueSources.join(' / ') || mainRes.provider_name,
      };
      state.lastResult = result;

      await dbApi.upsert({
        source_text: result.source_text,
        translated_text: result.translated_text,
        phonetic: result.phonetic,
        detected_lang: result.detected_lang,
        target_lang: result.target_lang,
        provider_name: result.provider_name,
        is_word: result.is_word,
        sources: result.sources,
        definitions: result.entries.slice(0, 8),
      });

      await renderResult(result);
    } catch (err) {
      $('status-chip').textContent = '请求失败';
      $('result-box').innerHTML = `<p style="color:var(--danger);margin:0;">翻译失败：${esc(err.message || err)}</p>`;
      $('dict-card').classList.add('hidden');
    }
  }

  async function renderResult(res) {
    $('mode-pill').textContent = res.is_word ? (res.is_hanzi ? '汉字词典' : '单词词典') : '句子翻译';
    $('status-chip').textContent = `${res.provider_name} · ${res.detected_lang} → ${res.target_lang}`;

    const starred = await dbApi.isStarred(res.source_text);
    $('star-btn').textContent = starred ? '★' : '☆';
    $('star-btn').classList.toggle('starred', starred);

    let html = '';
    if (res.is_word) {
      html += `<div class="word-head"><span class="word-title">${esc(res.source_text)}</span>`;
      if (res.phonetic) html += `<span class="word-phonetic">${esc(res.phonetic)}</span>`;
      html += `</div>`;
    }
    const ttsLabel = res.is_hanzi ? '汉语朗读' : `朗读 (${res.detected_lang || 'auto'})`;
    const audioButtons = [
      ...res.audios.slice(0, 2).map(([lbl, u]) => `<button type="button" class="audio-chip" data-url="${esc(u)}">🔊 ${esc(lbl)}</button>`),
      `<button type="button" class="audio-chip" data-tts="1">🔊 ${esc(ttsLabel)}</button>`,
    ];
    html += `<div class="audio-row">${audioButtons.join('')}</div>`;
    if (res.phonetics.length) {
      html += `<div class="phonetics-line">${res.phonetics.slice(0, 4).map(([l, v]) => `${esc(l)}: <b>${esc(v)}</b>`).join(' &nbsp;|&nbsp; ')}</div>`;
    }
    html += `<div class="trans-main">${esc(res.translated_text).replace(/\n/g, '<br>')}</div>`;
    $('result-box').innerHTML = html;

    $('result-box').querySelectorAll('.audio-chip').forEach((btn) => {
      btn.addEventListener('click', () => speak(res.source_text, res.detected_lang, btn.dataset.url || ''));
    });

    // Bottom Dictionary & Definitions card with explicit sources
    let dictHtml = '';
    if (res.reading_guide) {
      const srcTag = res.reading_guide_source ? `<span class="source-tag">来源：${esc(res.reading_guide_source)}</span> ` : '';
      dictHtml += `<div class="guide-box"><b>${res.is_hanzi ? '读音辨析' : '发音提示'}：</b>${srcTag}${esc(res.reading_guide)}</div>`;
    }
    if (res.entries.length) {
      const groups = new Map();
      for (const e of res.entries) {
        const k = `${e.source}||${e.source_url || ''}`;
        if (!groups.has(k)) groups.set(k, { source: e.source || res.provider_name, url: e.source_url || '', items: [] });
        groups.get(k).items.push(e);
      }
      for (const g of groups.values()) {
        const badge = g.url
          ? `<a class="source-tag" href="${esc(g.url)}" target="_blank" rel="noopener">来源：${esc(g.source)} ↗</a>`
          : `<span class="source-tag">来源：${esc(g.source)}</span>`;
        dictHtml += `<div class="source-group"><div class="source-head"><span class="source-title">${res.is_hanzi ? '汉字 / 词语释义' : '词语释义'}</span>${badge}</div>`;
        for (const item of g.items) {
          const posHtml = item.pos ? `<span class="pos-badge">${esc(item.pos)}</span>` : '';
          dictHtml += `<div class="entry-row">${posHtml}${esc((item.definitions || []).join('；'))}</div>`;
          if (item.examples && item.examples[0]) {
            dictHtml += `<div class="entry-ex">“${esc(item.examples[0])}”</div>`;
          }
        }
        dictHtml += `</div>`;
      }
    }
    if (dictHtml) {
      $('dict-card-title').textContent = res.is_hanzi
        ? '汉字读音与词典释义 · Dictionary & Definitions'
        : '词典释义与来源 · Dictionary & Definitions';
      $('dict-box').innerHTML = dictHtml;
      $('dict-card').classList.remove('hidden');
    } else {
      $('dict-card').classList.add('hidden');
    }
  }

  // ── Database View Logic ────────────────────────────────────────────────────
  function setDbTab(tab) {
    state.dbTab = tab;
    state.dbLangCategory = 'all';
    document.querySelectorAll('.db-tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
    refreshDbView();
  }

  function updateCheckedUI() {
    const n = state.checkedKeys.size;
    $('sel-count').textContent = `已勾选 ${n} 项`;
    $('del-checked-btn').textContent = `清理已勾选 (${n})`;
  }

  async function refreshDbView() {
    const all = await dbApi.getAll();
    const tabRecords = all.filter((r) => {
      if (state.dbTab === 'words' && !r.is_word) return false;
      if (state.dbTab === 'starred' && !r.starred) return false;
      return true;
    });

    // Compute per-language category counts for the active tab (生词本 / 词汇 / 全部)
    const catCounts = new Map();
    for (const r of tabRecords) {
      const [cid] = classifyLangCategory(r.detected_lang, r.source_text, r.is_ancient);
      catCounts.set(cid, (catCounts.get(cid) || 0) + 1);
    }
    const orderedCats = [...catCounts.keys()].sort(
      (a, b) => catCounts.get(b) - catCounts.get(a) || (LANG_CATEGORY_RANK[a] ?? 99) - (LANG_CATEGORY_RANK[b] ?? 99)
    );
    if (state.dbLangCategory !== 'all' && !catCounts.has(state.dbLangCategory)) {
      state.dbLangCategory = 'all';
    }

    // Render language category pills + sync dropdown
    const chipsEl = $('db-lang-chips');
    const chipItems = [['all', `全部 (${tabRecords.length})`], ...orderedCats.map((cid) => [cid, `${LANG_CATEGORY_LABELS[cid] || '其他语种'} (${catCounts.get(cid)})`])];
    chipsEl.innerHTML = chipItems
      .map(([cid, label]) => `<button type="button" class="lang-chip${state.dbLangCategory === cid ? ' active' : ''}" data-cat="${esc(cid)}">${esc(label)}</button>`)
      .join('');
    chipsEl.querySelectorAll('.lang-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.dbLangCategory = btn.dataset.cat || 'all';
        refreshDbView();
      });
    });

    const langSel = $('db-lang-filter');
    langSel.innerHTML = `<option value="all">全部语言 (${tabRecords.length})</option>` + orderedCats
      .map((cid) => `<option value="${esc(cid)}">${esc(LANG_CATEGORY_LABELS[cid] || '其他语种')} (${catCounts.get(cid)})</option>`)
      .join('');
    langSel.value = state.dbLangCategory;

    const q = $('db-search').value.trim().toLowerCase();
    const langFilter = state.dbLangCategory;
    const filtered = tabRecords.filter((r) => {
      const [cid] = classifyLangCategory(r.detected_lang, r.source_text, r.is_ancient);
      if (langFilter !== 'all' && cid !== langFilter) return false;
      if (q) {
        const hay = `${r.source_text} ${r.translated_text} ${r.phonetic} ${r.sources} ${JSON.stringify(r.definitions || [])}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    state.dbRecords = filtered;
    const validKeys = new Set(filtered.map((r) => r.normKey));
    for (const k of [...state.checkedKeys]) {
      if (!validKeys.has(k)) state.checkedKeys.delete(k);
    }

    const starredCount = all.filter((r) => r.starred).length;
    const wordCount = all.filter((r) => r.is_word).length;
    $('db-stats').textContent = `本地数据库 · 共 ${all.length} 条（词汇 ${wordCount} · 收藏 ${starredCount}）`;

    if (!filtered.length) {
      $('db-list').innerHTML = '<div class="card"><p class="placeholder">暂无匹配的查词记录。</p></div>';
      updateCheckedUI();
      return;
    }

    $('db-list').innerHTML = filtered.map((r) => {
      const checked = state.checkedKeys.has(r.normKey) ? 'checked' : '';
      const timeStr = new Date(r.timestamp || Date.now()).toLocaleDateString();
      const [, catLabel] = classifyLangCategory(r.detected_lang, r.source_text, r.is_ancient);
      const shortLang = catLabel.split(' / ')[0];
      return `
        <div class="db-item" data-key="${esc(r.normKey)}">
          <input type="checkbox" class="db-chk" ${checked} aria-label="勾选 ${esc(r.source_text)}" />
          <div class="db-item-body">
            <div class="db-item-top">
              <span class="db-item-word">${r.starred ? '★ ' : ''}${esc(r.source_text)}</span>
              <span class="lang-tag">${esc(shortLang)}</span>
              ${r.phonetic ? `<span class="db-item-ph">${esc(r.phonetic)}</span>` : ''}
            </div>
            <div class="db-item-trans">${esc(r.translated_text)}</div>
            <div class="db-item-meta">
              ${r.sources ? `<span>来源：${esc(r.sources)}</span>` : ''}
              <span>×${r.query_count || 1}</span>
              <span>${esc(timeStr)}</span>
            </div>
          </div>
        </div>`;
    }).join('');

    $('db-list').querySelectorAll('.db-item').forEach((row) => {
      const key = row.dataset.key;
      const rec = filtered.find((r) => r.normKey === key);
      row.querySelector('.db-chk').addEventListener('change', (e) => {
        if (e.target.checked) state.checkedKeys.add(key);
        else state.checkedKeys.delete(key);
        updateCheckedUI();
      });
      row.querySelector('.db-item-body').addEventListener('click', () => {
        if (!rec) return;
        $('source-input').value = rec.source_text;
        $('char-count').textContent = `${rec.source_text.length} / 5000`;
        switchView('translate');
        doTranslate();
      });
    });
    updateCheckedUI();
  }

  function getExportTargetRecords() {
    if (state.checkedKeys.size > 0) {
      return state.dbRecords.filter((r) => state.checkedKeys.has(r.normKey));
    }
    return state.dbRecords;
  }

  // ── Bootstrap ──────────────────────────────────────────────────────────────
  function init() {
    $('source-lang').innerHTML = SOURCE_LANGS.map(([c, l]) => `<option value="${c}">${l}</option>`).join('');
    $('target-lang').innerHTML = TARGET_LANGS.map(([c, l]) => `<option value="${c}">${l}</option>`).join('');
    $('provider-select').value = state.provider;
    $('llm-url').value = state.llmUrl;
    $('llm-model').value = state.llmModel;
    $('llm-key').value = state.llmKey;
    applyTheme(state.theme);

    $('theme-light-btn').addEventListener('click', () => applyTheme('light'));
    $('theme-dark-btn').addEventListener('click', () => applyTheme('dark'));
    $('provider-select').addEventListener('change', (e) => {
      state.provider = e.target.value;
      localStorage.setItem('dt_provider', state.provider);
    });
    $('swap-btn').addEventListener('click', () => {
      const s = $('source-lang').value;
      const t = $('target-lang').value;
      if (s === 'auto' || t === 'auto') { showToast('自动检测模式下无需互换'); return; }
      $('source-lang').value = t;
      $('target-lang').value = s;
    });
    $('source-input').addEventListener('input', () => {
      $('char-count').textContent = `${$('source-input').value.length} / 5000`;
    });
    $('source-input').addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') doTranslate();
    });
    $('translate-btn').addEventListener('click', doTranslate);
    $('clear-btn').addEventListener('click', () => {
      $('source-input').value = '';
      $('char-count').textContent = '0 / 5000';
      $('result-box').innerHTML = '<p class="placeholder">翻译结果、汉字拼音、多语种音标与朗读将显示在这里。</p>';
      $('dict-card').classList.add('hidden');
      state.lastResult = null;
    });
    $('copy-btn').addEventListener('click', async () => {
      if (!state.lastResult || !state.lastResult.translated_text) return;
      try {
        await navigator.clipboard.writeText(state.lastResult.translated_text);
        showToast('已复制译文');
      } catch {
        showToast('请长按译文复制');
      }
    });
    $('star-btn').addEventListener('click', async () => {
      if (!state.lastResult) return;
      const starred = await dbApi.toggleStar(state.lastResult.source_text);
      $('star-btn').textContent = starred ? '★' : '☆';
      $('star-btn').classList.toggle('starred', starred);
      showToast(starred ? '已加入生词本' : '已移出生词本');
    });

    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.addEventListener('click', () => switchView(btn.dataset.view));
    });
    document.querySelectorAll('.db-tab').forEach((btn) => {
      btn.addEventListener('click', () => setDbTab(btn.dataset.tab));
    });
    $('db-search').addEventListener('input', refreshDbView);
    $('db-lang-filter').addEventListener('change', (e) => {
      state.dbLangCategory = e.target.value || 'all';
      refreshDbView();
    });

    $('sel-all-btn').addEventListener('click', () => {
      state.dbRecords.forEach((r) => state.checkedKeys.add(r.normKey));
      refreshDbView();
    });
    $('sel-none-btn').addEventListener('click', () => {
      state.checkedKeys.clear();
      refreshDbView();
    });
    $('sel-inv-btn').addEventListener('click', () => {
      state.dbRecords.forEach((r) => {
        if (state.checkedKeys.has(r.normKey)) state.checkedKeys.delete(r.normKey);
        else state.checkedKeys.add(r.normKey);
      });
      refreshDbView();
    });
    $('sel-unstarred-btn').addEventListener('click', () => {
      state.checkedKeys.clear();
      state.dbRecords.filter((r) => !r.starred).forEach((r) => state.checkedKeys.add(r.normKey));
      refreshDbView();
    });

    $('del-checked-btn').addEventListener('click', async () => {
      const keys = [...state.checkedKeys];
      if (!keys.length) { showToast('请先手动勾选要清理的词条'); return; }
      if (!window.confirm(`确定从数据库中永久删除已勾选的 ${keys.length} 条记录吗？`)) return;
      await dbApi.deleteMany(keys);
      state.checkedKeys.clear();
      await refreshDbView();
      showToast(`已清理 ${keys.length} 条记录`);
    });
    $('clear-unstarred-btn').addEventListener('click', async () => {
      if (!window.confirm('确定清理所有未收藏的查词记录（保留生词本）吗？')) return;
      const n = await dbApi.clearUnstarred();
      state.checkedKeys.clear();
      await refreshDbView();
      showToast(`已清理 ${n} 条未收藏记录`);
    });
    $('clear-all-btn').addEventListener('click', async () => {
      if (!window.confirm('确定清空本地查词数据库中的全部记录吗？建议先导出备份。')) return;
      await dbApi.clearAll();
      state.checkedKeys.clear();
      await refreshDbView();
      showToast('已清空本地词库');
    });

    $('export-md-btn').addEventListener('click', () => triggerExport(getExportTargetRecords(), 'md'));
    $('export-csv-btn').addEventListener('click', () => triggerExport(getExportTargetRecords(), 'csv'));
    $('export-json-btn').addEventListener('click', () => triggerExport(getExportTargetRecords(), 'json'));

    $('save-settings-btn').addEventListener('click', () => {
      state.llmUrl = $('llm-url').value.trim() || 'https://api.deepseek.com/v1';
      state.llmModel = $('llm-model').value.trim() || 'deepseek-chat';
      state.llmKey = $('llm-key').value.trim();
      localStorage.setItem('dt_llm_url', state.llmUrl);
      localStorage.setItem('dt_llm_model', state.llmModel);
      localStorage.setItem('dt_llm_key', state.llmKey);
      $('settings-msg').textContent = '✓ 已保存';
      setTimeout(() => { $('settings-msg').textContent = ''; }, 1800);
    });
  }

  document.addEventListener('DOMContentLoaded', init);
})();
