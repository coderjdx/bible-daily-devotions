/**
 * store.js - IndexedDB & Local Storage Manager
 * Handles persistent offline storage for devotions, notes, images, offline scriptures, and settings.
 */

class DevotionStore {
  constructor() {
    this.dbName = 'DailyDevotionsDB';
    this.dbVersion = 5;
    this.db = null;
    this.initPromise = this.initDB();
  }

  async initDB() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(this.dbName, this.dbVersion);

      request.onupgradeneeded = (event) => {
        const db = event.target.result;

        // Store for completions: key is date string YYYY-MM-DD
        if (!db.objectStoreNames.contains('completions')) {
          db.createObjectStore('completions', { keyPath: 'date' });
        }

        // Store for notes: key is date string YYYY-MM-DD
        if (!db.objectStoreNames.contains('notes')) {
          db.createObjectStore('notes', { keyPath: 'date' });
        }

        // Store for journal images: key is date string YYYY-MM-DD
        if (!db.objectStoreNames.contains('images')) {
          db.createObjectStore('images', { keyPath: 'date' });
        }

        // Store for offline bible chapters: key is `${trans}_${bookId}_${chapter}`
        if (!db.objectStoreNames.contains('offline_chapters')) {
          db.createObjectStore('offline_chapters', { keyPath: 'id' });
        }

        // Store for settings: key is setting key
        if (!db.objectStoreNames.contains('settings')) {
          db.createObjectStore('settings', { keyPath: 'key' });
        }

        // Store for Text-To-Speech audio cache: key is TTS ID
        if (!db.objectStoreNames.contains('tts_audio_cache')) {
          db.createObjectStore('tts_audio_cache', { keyPath: 'id' });
        }

        // Store for Sunday church services: key is date string YYYY-MM-DD
        if (!db.objectStoreNames.contains('sunday_services')) {
          db.createObjectStore('sunday_services', { keyPath: 'date' });
        }

        // Store for Church special events: key is date string YYYY-MM-DD
        if (!db.objectStoreNames.contains('special_events')) {
          db.createObjectStore('special_events', { keyPath: 'date' });
        }

        // Store for verse highlights & bookmarks: key is id e.g. `${bookId}_${chapter}_${verse}`
        if (!db.objectStoreNames.contains('highlights')) {
          db.createObjectStore('highlights', { keyPath: 'id' });
        }
      };

      request.onsuccess = (event) => {
        this.db = event.target.result;
        resolve(this.db);
      };

      request.onerror = (event) => {
        console.error('IndexedDB error:', event.target.error);
        resolve(null); // fallback gracefully to localStorage
      };
    });
  }

  // Generic IDB helper
  async getStore(storeName, mode = 'readonly') {
    await this.initPromise;
    if (!this.db) return null;
    const tx = this.db.transaction(storeName, mode);
    return tx.objectStore(storeName);
  }

  // --- Completions ---
  async getCompletion(dateStr) {
    try {
      const store = await this.getStore('completions');
      if (store) {
        return new Promise((res) => {
          const req = store.get(dateStr);
          req.onsuccess = () => res(req.result || null);
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn('Fallback getCompletion', e);
    }
    const val = localStorage.getItem(`completion_${dateStr}`);
    return val ? JSON.parse(val) : null;
  }

  async getAllCompletions() {
    try {
      const store = await this.getStore('completions');
      if (store) {
        return new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => res(req.result || []);
          req.onerror = () => res([]);
        });
      }
    } catch (e) {
      console.warn('Fallback getAllCompletions', e);
    }
    const list = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith('completion_')) {
        list.push(JSON.parse(localStorage.getItem(key)));
      }
    }
    return list;
  }

  async setCompletion(dateStr, completionData) {
    try {
      const store = await this.getStore('completions', 'readwrite');
      if (store) {
        return new Promise((res, rej) => {
          const req = store.put({ date: dateStr, ...completionData });
          req.onsuccess = () => res(true);
          req.onerror = (e) => rej(e);
        });
      }
    } catch (e) {
      console.warn('Fallback setCompletion', e);
    }
    localStorage.setItem(`completion_${dateStr}`, JSON.stringify({ date: dateStr, ...completionData }));
    return true;
  }

  async removeCompletion(dateStr) {
    try {
      const store = await this.getStore('completions', 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.delete(dateStr);
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback removeCompletion', e);
    }
    localStorage.removeItem(`completion_${dateStr}`);
    return true;
  }

  // --- Notes ---
  async getNote(dateStr) {
    try {
      const store = await this.getStore('notes');
      if (store) {
        return new Promise((res) => {
          const req = store.get(dateStr);
          req.onsuccess = () => res(req.result ? req.result.note : '');
          req.onerror = () => res('');
        });
      }
    } catch (e) {
      console.warn('Fallback getNote', e);
    }
    return localStorage.getItem(`note_${dateStr}`) || '';
  }

  async saveNote(dateStr, noteText, tags = []) {
    const updatedAt = new Date().toISOString();
    const tagList = Array.isArray(tags) ? tags : [];
    try {
      const store = await this.getStore('notes', 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.put({ date: dateStr, note: noteText, tags: tagList, updatedAt });
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback saveNote', e);
    }
    localStorage.setItem(`note_${dateStr}`, noteText);
    localStorage.setItem(`note_tags_${dateStr}`, JSON.stringify(tagList));
    return true;
  }

  async getNoteRecord(dateStr) {
    try {
      const store = await this.getStore('notes');
      if (store) {
        return new Promise((res) => {
          const req = store.get(dateStr);
          req.onsuccess = () => {
            if (req.result) {
              res({
                date: req.result.date || dateStr,
                note: req.result.note || '',
                tags: Array.isArray(req.result.tags) ? req.result.tags : [],
                updatedAt: req.result.updatedAt || ''
              });
            } else {
              res(null);
            }
          };
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn('Fallback getNoteRecord', e);
    }
    const val = localStorage.getItem(`note_${dateStr}`);
    if (!val) return null;
    let tags = [];
    try {
      tags = JSON.parse(localStorage.getItem(`note_tags_${dateStr}`) || '[]');
    } catch (e) {}
    return { date: dateStr, note: val, tags, updatedAt: '' };
  }

  async removeNote(dateStr) {
    try {
      const store = await this.getStore('notes', 'readwrite');
      if (store) {
        await new Promise((res) => {
          const req = store.delete(dateStr);
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback removeNote', e);
    }
    try {
      localStorage.removeItem(`note_${dateStr}`);
      localStorage.removeItem(`note_tags_${dateStr}`);
    } catch (e) {}
    return true;
  }

  async deleteNote(dateStr) {
    return this.removeNote(dateStr);
  }

  async getAllNotes() {
    try {
      const store = await this.getStore('notes');
      if (store) {
        return new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => {
            const list = (req.result || []).map(r => ({
              ...r,
              tags: Array.isArray(r.tags) ? r.tags : []
            }));
            res(list);
          };
          req.onerror = () => res([]);
        });
      }
    } catch (e) {
      console.warn('Fallback getAllNotes', e);
    }
    const list = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith('note_') && !key.startsWith('note_tags_')) {
        const date = key.replace('note_', '');
        let tags = [];
        try {
          tags = JSON.parse(localStorage.getItem(`note_tags_${date}`) || '[]');
        } catch (e) {}
        list.push({ date, note: localStorage.getItem(key), tags, updatedAt: new Date().toISOString() });
      }
    }
    return list;
  }

  // --- Shared Church Service & Special Event Record Helpers ---
  _normalizeEventRecord(rec, dateStr, includeEventName = false, imgPrefix = 'sunday') {
    if (!rec) return null;
    let images = [];
    if (Array.isArray(rec.images)) {
      images = rec.images.map((img, idx) => ({
        id: img.id || `${imgPrefix}_img_${rec.date || dateStr}_${idx}_${Date.now()}`,
        dataUrl: img.dataUrl || '',
        filename: img.filename || `${imgPrefix}_photo_${idx + 1}.jpg`,
        timestamp: img.timestamp || rec.updatedAt || new Date().toISOString()
      })).filter(img => Boolean(img.dataUrl));
    }
    const base = {
      date: rec.date || dateStr,
      attended: Boolean(rec.attended),
      title: (rec.title || '').trim(),
      speaker: (rec.speaker || '').trim(),
      notes: (rec.notes || '').trim(),
      tags: Array.isArray(rec.tags) ? rec.tags : [],
      images,
      updatedAt: rec.updatedAt || new Date().toISOString()
    };
    if (includeEventName) {
      base.eventName = (rec.eventName || '').trim();
      base.eventTime = (typeof rec.eventTime === 'string') ? rec.eventTime.trim() : '';
      base.reminderEnabled = Boolean(rec.reminderEnabled);
      const allowedOffsets = ['0', '15', '60', '1440', 'morning'];
      base.reminderOffsets = Array.isArray(rec.reminderOffsets)
        ? rec.reminderOffsets.map(o => String(o)).filter(o => allowedOffsets.includes(o))
        : [];
      base.seriesId = (typeof rec.seriesId === 'string') ? rec.seriesId.trim() : '';
      base.seriesName = (typeof rec.seriesName === 'string') ? rec.seriesName.trim() : '';
      base.dayLabel = (typeof rec.dayLabel === 'string') ? rec.dayLabel.trim() : '';
    }
    return base;
  }

  async _getEventRecord(storeName, lsPrefix, dateStr, includeEventName = false, imgPrefix = 'sunday') {
    try {
      const store = await this.getStore(storeName);
      if (store) {
        return new Promise((res) => {
          const req = store.get(dateStr);
          req.onsuccess = () => res(this._normalizeEventRecord(req.result, dateStr, includeEventName, imgPrefix));
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn(`Fallback get ${storeName}`, e);
    }
    const val = localStorage.getItem(`${lsPrefix}${dateStr}`);
    if (!val) return null;
    try {
      return this._normalizeEventRecord(JSON.parse(val), dateStr, includeEventName, imgPrefix);
    } catch (e) {
      return null;
    }
  }

  async _saveEventRecord(storeName, lsPrefix, dateStr, data, includeEventName = false) {
    if (!dateStr || typeof dateStr !== 'string') return false;
    const updatedAt = new Date().toISOString();
    const images = Array.isArray(data.images) ? data.images.filter(img => img && img.dataUrl) : [];
    const record = {
      date: dateStr,
      attended: Boolean(data.attended),
      title: (data.title || '').trim(),
      speaker: (data.speaker || '').trim(),
      notes: (data.notes || '').trim(),
      tags: Array.isArray(data.tags) ? data.tags : [],
      images,
      updatedAt
    };
    if (includeEventName) {
      record.eventName = (data.eventName || '').trim();
      record.eventTime = (typeof data.eventTime === 'string') ? data.eventTime.trim() : '';
      record.reminderEnabled = Boolean(data.reminderEnabled);
      const allowedOffsets = ['0', '15', '60', '1440', 'morning'];
      record.reminderOffsets = Array.isArray(data.reminderOffsets)
        ? data.reminderOffsets.map(o => String(o)).filter(o => allowedOffsets.includes(o))
        : [];
      record.seriesId = (typeof data.seriesId === 'string') ? data.seriesId.trim() : '';
      record.seriesName = (typeof data.seriesName === 'string') ? data.seriesName.trim() : '';
      record.dayLabel = (typeof data.dayLabel === 'string') ? data.dayLabel.trim() : '';
    }
    try {
      const store = await this.getStore(storeName, 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.put(record);
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn(`Fallback save ${storeName}`, e);
    }
    localStorage.setItem(`${lsPrefix}${dateStr}`, JSON.stringify(record));
    return true;
  }

  async _deleteEventRecord(storeName, lsPrefix, dateStr) {
    try {
      const store = await this.getStore(storeName, 'readwrite');
      if (store) {
        await new Promise((res) => {
          const req = store.delete(dateStr);
          req.onsuccess = req.onerror = () => res(true);
        });
      }
    } catch (e) {
      console.warn(`Fallback delete ${storeName}`, e);
    }
    try {
      localStorage.removeItem(`${lsPrefix}${dateStr}`);
    } catch (e) {}
    return true;
  }

  async _getAllEventRecords(storeName, lsPrefix, includeEventName = false, imgPrefix = 'sunday') {
    try {
      const store = await this.getStore(storeName);
      if (store) {
        return await new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => {
            const raw = req.result || [];
            res(raw.map(r => this._normalizeEventRecord(r, r.date, includeEventName, imgPrefix)).filter(Boolean));
          };
          req.onerror = () => res([]);
        });
      }
    } catch (e) {
      console.warn(`Fallback getAll ${storeName}`, e);
    }
    const list = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith(lsPrefix)) {
        try {
          const parsed = JSON.parse(localStorage.getItem(key));
          const norm = this._normalizeEventRecord(parsed, key.replace(lsPrefix, ''), includeEventName, imgPrefix);
          if (norm) list.push(norm);
        } catch (e) {}
      }
    }
    return list;
  }

  // --- Sunday Church Services ---
  _normalizeSundayRecord(rec, dateStr) {
    return this._normalizeEventRecord(rec, dateStr, false, 'sunday');
  }

  async getSundayService(dateStr) {
    return this._getEventRecord('sunday_services', 'sunday_service_', dateStr, false, 'sunday');
  }

  async saveSundayService(dateStr, data) {
    return this._saveEventRecord('sunday_services', 'sunday_service_', dateStr, data, false);
  }

  async addSundayServiceImage(dateStr, dataUrl, filename) {
    let rec = await this.getSundayService(dateStr);
    if (!rec) {
      rec = { date: dateStr, attended: true, title: '', speaker: '', notes: '', tags: [], images: [] };
    }
    const images = Array.isArray(rec.images) ? [...rec.images] : [];
    images.push({
      id: `sunday_img_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`,
      dataUrl,
      filename: filename || `sunday_photo_${images.length + 1}.jpg`,
      timestamp: new Date().toISOString()
    });
    rec.images = images;
    await this.saveSundayService(dateStr, rec);
    return rec;
  }

  async removeSundayServiceImage(dateStr, imageId) {
    const rec = await this.getSundayService(dateStr);
    if (!rec) return true;
    rec.images = (rec.images || []).filter(img => img.id !== imageId);
    await this.saveSundayService(dateStr, rec);
    return true;
  }

  async deleteSundayService(dateStr) {
    return this._deleteEventRecord('sunday_services', 'sunday_service_', dateStr);
  }

  async getAllSundayServices() {
    return this._getAllEventRecords('sunday_services', 'sunday_service_', false, 'sunday');
  }

  // --- Church Special Events ---
  _normalizeSpecialEventRecord(rec, dateStr) {
    return this._normalizeEventRecord(rec, dateStr, true, 'special');
  }

  async getSpecialEvent(dateStr) {
    return this._getEventRecord('special_events', 'special_event_', dateStr, true, 'special');
  }

  async saveSpecialEvent(dateStr, data) {
    return this._saveEventRecord('special_events', 'special_event_', dateStr, data, true);
  }

  async addSpecialEventImage(dateStr, dataUrl, filename) {
    let rec = await this.getSpecialEvent(dateStr);
    if (!rec) {
      rec = {
        date: dateStr,
        eventName: '',
        eventTime: '',
        reminderEnabled: false,
        reminderOffsets: [],
        attended: true,
        title: '',
        speaker: '',
        notes: '',
        tags: [],
        images: []
      };
    }
    const images = Array.isArray(rec.images) ? [...rec.images] : [];
    images.push({
      id: `special_img_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`,
      dataUrl,
      filename: filename || `special_photo_${images.length + 1}.jpg`,
      timestamp: new Date().toISOString()
    });
    rec.images = images;
    await this.saveSpecialEvent(dateStr, rec);
    return rec;
  }

  async removeSpecialEventImage(dateStr, imageId) {
    const rec = await this.getSpecialEvent(dateStr);
    if (!rec) return true;
    rec.images = (rec.images || []).filter(img => img.id !== imageId);
    await this.saveSpecialEvent(dateStr, rec);
    return true;
  }

  async deleteSpecialEvent(dateStr) {
    return this._deleteEventRecord('special_events', 'special_event_', dateStr);
  }

  async deleteSpecialEventSeries(seriesId) {
    if (!seriesId) return 0;
    const allEvents = await this.getAllSpecialEvents();
    let deleted = 0;
    for (const ev of allEvents || []) {
      if (ev && ev.seriesId === seriesId && ev.date) {
        await this.deleteSpecialEvent(ev.date);
        deleted++;
      }
    }
    return deleted;
  }

  async getAllSpecialEvents() {
    return this._getAllEventRecords('special_events', 'special_event_', true, 'special');
  }

  // --- Aggregate Tags Query (Devotions + Sunday Services) ---
  async getAllTags() {
    const tagSet = new Set();
    const notes = await this.getAllNotes();
    notes.forEach(n => {
      if (Array.isArray(n.tags)) {
        n.tags.forEach(t => {
          const clean = t.trim().replace(/^#+/, '');
          if (clean) tagSet.add(clean);
        });
      }
      if (n.note && typeof n.note === 'string') {
        try {
          const parsed = JSON.parse(n.note);
          if (parsed && Array.isArray(parsed.tags)) {
            parsed.tags.forEach(t => {
              const clean = t.trim().replace(/^#+/, '');
              if (clean) tagSet.add(clean);
            });
          }
        } catch (e) {}
      }
    });

    const services = await this.getAllSundayServices();
    const specialEvents = await this.getAllSpecialEvents();
    [...services, ...specialEvents].forEach(s => {
      if (Array.isArray(s.tags)) {
        s.tags.forEach(t => {
          const clean = t.trim().replace(/^#+/, '');
          if (clean) tagSet.add(clean);
        });
      }
    });

    return Array.from(tagSet).sort((a, b) => a.localeCompare(b));
  }

  // --- Verse Highlights & Bookmarks ---
  async getHighlight(id) {
    try {
      const store = await this.getStore('highlights');
      if (store) {
        return new Promise((res) => {
          const req = store.get(id);
          req.onsuccess = () => res(req.result || null);
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn('Fallback getHighlight', e);
    }
    const val = localStorage.getItem(`highlight_${id}`);
    return val ? JSON.parse(val) : null;
  }

  async saveHighlight(data) {
    if (!data || !data.id) return false;
    const updatedAt = new Date().toISOString();
    const record = {
      id: data.id,
      reference: data.reference || '',
      bookId: data.bookId || '',
      bookName: data.bookName || '',
      chapter: Number(data.chapter) || 1,
      verse: Number(data.verse) || 1,
      color: data.color || 'gold',
      text: (data.text || '').trim(),
      translation: data.translation || 'BSB',
      isBookmarked: Boolean(data.isBookmarked),
      dayNum: data.dayNum ? Number(data.dayNum) : null,
      dateStr: data.dateStr || '',
      updatedAt
    };
    try {
      const store = await this.getStore('highlights', 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.put(record);
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback saveHighlight', e);
    }
    localStorage.setItem(`highlight_${data.id}`, JSON.stringify(record));
    return true;
  }

  async deleteHighlight(id) {
    try {
      const store = await this.getStore('highlights', 'readwrite');
      if (store) {
        await new Promise((res) => {
          const req = store.delete(id);
          req.onsuccess = req.onerror = () => res(true);
        });
      }
    } catch (e) {
      console.warn('Fallback deleteHighlight', e);
    }
    try {
      localStorage.removeItem(`highlight_${id}`);
    } catch (e) {}
    return true;
  }

  async getAllHighlights() {
    try {
      const store = await this.getStore('highlights');
      if (store) {
        return new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => res(req.result || []);
          req.onerror = () => res([]);
        });
      }
    } catch (e) {
      console.warn('Fallback getAllHighlights', e);
    }
    const list = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith('highlight_')) {
        try {
          list.push(JSON.parse(localStorage.getItem(key)));
        } catch (e) {}
      }
    }
    return list;
  }

  // --- Images ---
  _normalizeImageRecord(rec, dateStr) {
    if (!rec) return null;
    let images = [];
    if (Array.isArray(rec.images) && rec.images.length > 0) {
      images = rec.images.map((img, idx) => ({
        id: img.id || `img_${rec.date || dateStr}_${idx}_${Date.now()}`,
        dataUrl: img.dataUrl || '',
        filename: img.filename || `photo_${idx + 1}.jpg`,
        timestamp: img.timestamp || rec.timestamp || new Date().toISOString()
      })).filter(img => Boolean(img.dataUrl));
    } else if (rec.dataUrl) {
      images = [{
        id: `img_${rec.date || dateStr}_legacy`,
        dataUrl: rec.dataUrl,
        filename: rec.filename || `devotion_${rec.date || dateStr}.jpg`,
        timestamp: rec.timestamp || new Date().toISOString()
      }];
    }
    if (images.length === 0) return null;
    return {
      date: rec.date || dateStr,
      images,
      dataUrl: images[0]?.dataUrl || '',
      filename: images[0]?.filename || '',
      timestamp: images[0]?.timestamp || rec.timestamp || new Date().toISOString()
    };
  }

  async getImage(dateStr) {
    try {
      const store = await this.getStore('images');
      if (store) {
        return new Promise((res) => {
          const req = store.get(dateStr);
          req.onsuccess = () => res(this._normalizeImageRecord(req.result, dateStr));
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn('Fallback getImage', e);
    }
    const val = localStorage.getItem(`img_${dateStr}`);
    if (!val) return null;
    try {
      return this._normalizeImageRecord(JSON.parse(val), dateStr);
    } catch (e) {
      return null;
    }
  }

  async saveImage(dateStr, dataUrl, filename) {
    return this.addImage(dateStr, dataUrl, filename);
  }

  async addImage(dateStr, dataUrl, filename) {
    const existing = await this.getImage(dateStr);
    const images = (existing && Array.isArray(existing.images)) ? [...existing.images] : [];
    const newImage = {
      id: `img_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`,
      dataUrl,
      filename: filename || `devotion_${dateStr}_${images.length + 1}.jpg`,
      timestamp: new Date().toISOString()
    };
    images.push(newImage);

    const record = {
      date: dateStr,
      images,
      dataUrl: images[0].dataUrl,
      filename: images[0].filename,
      timestamp: newImage.timestamp
    };

    try {
      const store = await this.getStore('images', 'readwrite');
      if (store) {
        return new Promise((res, rej) => {
          const req = store.put(record);
          req.onsuccess = () => res(record);
          req.onerror = (e) => rej(e);
        });
      }
    } catch (e) {
      console.warn('Fallback addImage', e);
    }
    try {
      localStorage.setItem(`img_${dateStr}`, JSON.stringify(record));
    } catch (err) {
      console.warn('Image too large for localStorage fallback');
    }
    return record;
  }

  async removeDayImage(dateStr, imageId) {
    const existing = await this.getImage(dateStr);
    if (!existing || !existing.images || existing.images.length === 0) {
      return this.removeImage(dateStr);
    }
    const filtered = existing.images.filter(img => img.id !== imageId);
    if (filtered.length === 0) {
      return this.removeImage(dateStr);
    }
    const record = {
      date: dateStr,
      images: filtered,
      dataUrl: filtered[0].dataUrl,
      filename: filtered[0].filename,
      timestamp: new Date().toISOString()
    };
    try {
      const store = await this.getStore('images', 'readwrite');
      if (store) {
        await new Promise((res, rej) => {
          const req = store.put(record);
          req.onsuccess = () => res(true);
          req.onerror = (e) => rej(e);
        });
      }
    } catch (e) {
      console.warn('Fallback removeDayImage', e);
    }
    try {
      localStorage.setItem(`img_${dateStr}`, JSON.stringify(record));
    } catch (err) {}
    return true;
  }

  async removeImage(dateStr) {
    try {
      const store = await this.getStore('images', 'readwrite');
      if (store) {
        await new Promise((res) => {
          const req = store.delete(dateStr);
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback removeImage', e);
    }
    try {
      localStorage.removeItem(`img_${dateStr}`);
    } catch (e) {}
    return true;
  }

  async deleteImage(dateStr) {
    return this.removeImage(dateStr);
  }

  async getAllImages() {
    let list = [];
    try {
      const store = await this.getStore('images');
      if (store) {
        list = await new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => {
            const raw = req.result || [];
            res(raw.map(r => this._normalizeImageRecord(r, r.date)).filter(Boolean));
          };
          req.onerror = () => res([]);
        });
        return list;
      }
    } catch (e) {
      console.warn('Fallback getAllImages', e);
    }
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith('img_')) {
        try {
          const parsed = JSON.parse(localStorage.getItem(key));
          const norm = this._normalizeImageRecord(parsed, key.replace('img_', ''));
          if (norm) list.push(norm);
        } catch (e) {}
      }
    }
    return list;
  }

  // --- Offline Bible Chapters ---
  async getOfflineChapter(trans, bookId, chapter) {
    const id = `${trans}_${bookId}_${chapter}`;
    try {
      const store = await this.getStore('offline_chapters');
      if (store) {
        return new Promise((res) => {
          const req = store.get(id);
          req.onsuccess = () => res(req.result ? req.result.data : null);
          req.onerror = () => res(null);
        });
      }
    } catch (e) {
      console.warn('Fallback getOfflineChapter', e);
    }
    return null;
  }

  async saveOfflineChapter(trans, bookId, chapter, chapterData) {
    const id = `${trans}_${bookId}_${chapter}`;
    try {
      const store = await this.getStore('offline_chapters', 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.put({ id, trans, bookId, chapter, data: chapterData, savedAt: Date.now() });
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback saveOfflineChapter', e);
    }
    return false;
  }

  async countOfflineChapters(trans = null) {
    try {
      const store = await this.getStore('offline_chapters');
      if (store) {
        return new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => {
            const list = req.result || [];
            if (!trans) res(list.length);
            else res(list.filter(x => x.trans === trans).length);
          };
          req.onerror = () => res(0);
        });
      }
    } catch (e) {
      return 0;
    }
    return 0;
  }

  async countOfflineChaptersForMonth(transId, scheduleDays) {
    const requiredKeys = new Set();
    if (Array.isArray(scheduleDays)) {
      scheduleDays.forEach(d => {
        (d.passages || []).forEach(p => {
          requiredKeys.add(`${transId}_${p.bookId}_${p.chapter}`);
        });
      });
    }
    const total = requiredKeys.size;
    if (total === 0) return { cached: 0, total: 0 };

    const cachedSet = new Set();
    try {
      const store = await this.getStore('offline_chapters');
      if (store) {
        await new Promise((res) => {
          const req = store.getAll();
          req.onsuccess = () => {
            (req.result || []).forEach(x => {
              if (x && x.id && requiredKeys.has(x.id)) {
                cachedSet.add(x.id);
              }
            });
            res(true);
          };
          req.onerror = () => res(false);
        });
      }
    } catch (e) {}

    // Include in-memory preloaded BSB chapters for instant accurate count
    if (transId === 'BSB' && window.bibleService && window.bibleService.preloadedVerses) {
      requiredKeys.forEach(k => {
        if (window.bibleService.preloadedVerses[k]) {
          cachedSet.add(k);
        }
      });
    }

    return { cached: cachedSet.size, total };
  }

  async clearOfflineChapters() {
    try {
      const store = await this.getStore('offline_chapters', 'readwrite');
      if (store) {
        return new Promise((res) => {
          const req = store.clear();
          req.onsuccess = () => res(true);
          req.onerror = () => res(false);
        });
      }
    } catch (e) {
      console.warn('Fallback clearOfflineChapters', e);
    }
    return false;
  }

  // --- Specific Scoped Deletion Operations (Requirement 5) ---

  /**
   * 1. Delete All Journal Entries
   * @param {string|null} scopeMonth - e.g. "2026-11" or null for all months
   */
  async deleteJournalEntries(scopeMonth = null) {
    let datesToDelete = [];
    if (scopeMonth) {
      const allNotes = await this.getAllNotes();
      datesToDelete = allNotes.filter(n => n.date && n.date.startsWith(scopeMonth)).map(n => n.date);
    }

    try {
      const store = await this.getStore('notes', 'readwrite');
      if (store) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = store.clear();
            req.onsuccess = () => res(true);
            req.onerror = () => res(false);
          });
        } else if (datesToDelete.length > 0) {
          await new Promise((res) => {
            let pending = datesToDelete.length;
            datesToDelete.forEach(d => {
              const req = store.delete(d);
              req.onsuccess = req.onerror = () => {
                pending--;
                if (pending <= 0) res(true);
              };
            });
          });
        }
      }
    } catch (e) {
      console.warn('deleteJournalEntries error', e);
    }

    // Clean localStorage fallback
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && k.startsWith('note_')) {
        const dStr = k.replace('note_', '');
        if (!scopeMonth || dStr.startsWith(scopeMonth)) {
          localStorage.removeItem(k);
        }
      }
    }
    return true;
  }

  /**
   * 2. Delete All Images
   * @param {string|null} scopeMonth - e.g. "2026-11" or null for all months
   */
  async deleteImages(scopeMonth = null) {
    let datesToDelete = [];
    if (scopeMonth) {
      const allImgs = await this.getAllImages();
      datesToDelete = allImgs.filter(img => img.date && img.date.startsWith(scopeMonth)).map(img => img.date);
    }

    try {
      const store = await this.getStore('images', 'readwrite');
      if (store) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = store.clear();
            req.onsuccess = () => res(true);
            req.onerror = () => res(false);
          });
        } else if (datesToDelete.length > 0) {
          await new Promise((res) => {
            let pending = datesToDelete.length;
            datesToDelete.forEach(d => {
              const req = store.delete(d);
              req.onsuccess = req.onerror = () => {
                pending--;
                if (pending <= 0) res(true);
              };
            });
          });
        }
      }
    } catch (e) {
      console.warn('deleteImages error', e);
    }

    // Also clear images from Sunday services and Church special events in scope
    try {
      const services = await this.getAllSundayServices();
      for (const s of services) {
        if (!scopeMonth || (s.date && s.date.startsWith(scopeMonth))) {
          if (Array.isArray(s.images) && s.images.length > 0) {
            s.images = [];
            await this.saveSundayService(s.date, s);
          }
        }
      }
      const events = await this.getAllSpecialEvents();
      for (const ev of events) {
        if (!scopeMonth || (ev.date && ev.date.startsWith(scopeMonth))) {
          if (Array.isArray(ev.images) && ev.images.length > 0) {
            ev.images = [];
            await this.saveSpecialEvent(ev.date, ev);
          }
        }
      }
    } catch (e) {
      console.warn('deleteImages from sunday_services/special_events error', e);
    }

    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && k.startsWith('img_')) {
        const dStr = k.replace('img_', '');
        if (!scopeMonth || dStr.startsWith(scopeMonth)) {
          localStorage.removeItem(k);
        }
      }
    }
    return true;
  }

  /**
   * 3. Delete Scripture Data
   * @param {string|null} scopeMonth - e.g. "2026-11" or null for all months
   */
  async deleteScriptureData(scopeMonth = null) {
    try {
      const store = await this.getStore('offline_chapters', 'readwrite');
      if (store) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = store.clear();
            req.onsuccess = () => res(true);
            req.onerror = () => res(false);
          });
        } else {
          // If month specified, delete chapters that belong to that month schedule
          const sched = window.bibleService ? window.bibleService.getMonthSchedule(scopeMonth) : null;
          if (sched && sched.days) {
            await new Promise((res) => {
              const keys = [];
              for (const d of sched.days) {
                for (const p of d.passages) {
                  keys.push(`BSB_${p.bookId}_${p.chapter}`);
                  keys.push(`tgl_bib_${p.bookId}_${p.chapter}`);
                  keys.push(`ENGWEBP_${p.bookId}_${p.chapter}`);
                  keys.push(`eng_kjv_${p.bookId}_${p.chapter}`);
                  keys.push(`tgl_ulb_${p.bookId}_${p.chapter}`);
                }
              }
              let pending = keys.length;
              if (pending === 0) return res(true);
              keys.forEach(k => {
                const req = store.delete(k);
                req.onsuccess = req.onerror = () => {
                  pending--;
                  if (pending <= 0) res(true);
                };
              });
            });
          } else {
            await new Promise((res) => {
              const req = store.clear();
              req.onsuccess = () => res(true);
              req.onerror = () => res(false);
            });
          }
        }
      }
    } catch (e) {
      console.warn('deleteScriptureData error', e);
    }
    return true;
  }

  /**
   * 4. Reset Devotion Progress (will delete journal entries and images as well)
   * @param {string|null} scopeMonth - e.g. "2026-12" or null for all months
   */
  async resetDevotionProgress(scopeMonth = null) {
    let datesToDelete = [];
    if (scopeMonth) {
      const allComp = await this.getAllCompletions();
      datesToDelete = allComp.filter(c => c.date && c.date.startsWith(scopeMonth)).map(c => c.date);
    }

    try {
      // A. Delete completions
      const compStore = await this.getStore('completions', 'readwrite');
      if (compStore) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = compStore.clear();
            req.onsuccess = () => res(true);
            req.onerror = () => res(false);
          });
        } else if (datesToDelete.length > 0) {
          await new Promise((res) => {
            let pending = datesToDelete.length;
            datesToDelete.forEach(d => {
              const req = compStore.delete(d);
              req.onsuccess = req.onerror = () => {
                pending--;
                if (pending <= 0) res(true);
              };
            });
          });
        }
      }
    } catch (e) {
      console.warn('resetDevotionProgress completions error', e);
    }

    // Clean localStorage completions
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && k.startsWith('completion_')) {
        const dStr = k.replace('completion_', '');
        if (!scopeMonth || dStr.startsWith(scopeMonth)) {
          localStorage.removeItem(k);
        }
      }
    }

    // B. Also delete journal entries, images, and Sunday services as required!
    await this.deleteJournalEntries(scopeMonth);
    await this.deleteImages(scopeMonth);

    try {
      const sunStore = await this.getStore('sunday_services', 'readwrite');
      if (sunStore) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = sunStore.clear();
            req.onsuccess = req.onerror = () => res(true);
          });
        } else {
          const allServices = await this.getAllSundayServices();
          for (const s of allServices) {
            if (s.date && s.date.startsWith(scopeMonth)) {
              await this.deleteSundayService(s.date);
            }
          }
        }
      }
    } catch (e) {}

    try {
      const evStore = await this.getStore('special_events', 'readwrite');
      if (evStore) {
        if (!scopeMonth) {
          await new Promise((res) => {
            const req = evStore.clear();
            req.onsuccess = req.onerror = () => res(true);
          });
        } else {
          const allEvents = await this.getAllSpecialEvents();
          for (const ev of allEvents) {
            if (ev.date && ev.date.startsWith(scopeMonth)) {
              await this.deleteSpecialEvent(ev.date);
            }
          }
        }
      }
    } catch (e) {}

    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && (k.startsWith('sunday_service_') || k.startsWith('special_event_'))) {
        const dStr = k.replace(/^sunday_service_|^special_event_/, '');
        if (!scopeMonth || dStr.startsWith(scopeMonth)) {
          localStorage.removeItem(k);
        }
      }
    }

    return true;
  }

  /**
   * 6. Delete All Data (Complete Factory Wipe)
   */
  async deleteAllData() {
    await this.resetDevotionProgress(null);
    await this.deleteScriptureData(null);

    try {
      const ttsStore = await this.getStore('tts_audio_cache', 'readwrite');
      if (ttsStore) {
        await new Promise((res) => {
          const req = ttsStore.clear();
          req.onsuccess = req.onerror = () => res(true);
        });
      }
    } catch (e) {}

    // Clear highlights from IDB
    try {
      const hlStore = await this.getStore('highlights', 'readwrite');
      if (hlStore) {
        await new Promise((res) => {
          const req = hlStore.clear();
          req.onsuccess = req.onerror = () => res(true);
        });
      }
    } catch (e) {}

    // Clear settings from IDB if present
    try {
      const settingsStore = await this.getStore('settings', 'readwrite');
      if (settingsStore) {
        await new Promise((res) => {
          const req = settingsStore.clear();
          req.onsuccess = req.onerror = () => res(true);
        });
      }
    } catch (e) {}

    // Clear all localStorage
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && (k.startsWith('setting_') || k.startsWith('note_') || k.startsWith('img_') || k.startsWith('completion_') || k.startsWith('tts_') || k.startsWith('sunday_service_') || k.startsWith('special_event_') || k.startsWith('highlight_'))) {
        localStorage.removeItem(k);
      }
    }
    return true;
  }

  // --- Data Management & Counts ---
  async getDataCounts(scopeMonth = null) {
    const allCompletions = await this.getAllCompletions();
    const allNotes = await this.getAllNotes();
    const allImages = await this.getAllImages();
    const allSundayServices = await this.getAllSundayServices();
    const allSpecialEvents = await this.getAllSpecialEvents();
    const allHighlights = await this.getAllHighlights();
    const offlineChapters = await this.countOfflineChapters();

    const filterMonth = (list, dateKey = 'date') => {
      if (!scopeMonth) return list;
      return list.filter(item => item[dateKey] && item[dateKey].startsWith(scopeMonth));
    };

    const completions = filterMonth(allCompletions);
    const notes = filterMonth(allNotes).filter(n => n.note && n.note.trim().length > 0);
    const images = filterMonth(allImages);

    let totalPhotosCount = 0;
    images.forEach(rec => {
      totalPhotosCount += (rec.images ? rec.images.length : (rec.dataUrl ? 1 : 0));
    });
    filterMonth(allSundayServices).forEach(rec => {
      if (Array.isArray(rec.images)) {
        totalPhotosCount += rec.images.length;
      }
    });
    filterMonth(allSpecialEvents).forEach(rec => {
      if (Array.isArray(rec.images)) {
        totalPhotosCount += rec.images.length;
      }
    });

    return {
      completionsCount: completions.length,
      notesCount: notes.length,
      imagesCount: totalPhotosCount,
      highlightsCount: allHighlights.length,
      offlineChaptersCount: offlineChapters
    };
  }

  async exportAllData() {
    const completions = await this.getAllCompletions();
    const notes = await this.getAllNotes();
    const images = await this.getAllImages();
    const sundayServices = await this.getAllSundayServices();
    const specialEvents = await this.getAllSpecialEvents();
    const highlights = await this.getAllHighlights();
    const settings = {};
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith('setting_')) {
        settings[k.replace('setting_', '')] = this.getSetting(k.replace('setting_', ''));
      }
    }

    return {
      version: 5,
      appName: 'Daily Devotions',
      exportedAt: new Date().toISOString(),
      completions,
      notes,
      images,
      sundayServices,
      specialEvents,
      highlights,
      settings
    };
  }

  async importData(imported) {
    if (!imported || typeof imported !== 'object') {
      throw new Error('Invalid backup file format');
    }

    // 1. Import completions
    if (Array.isArray(imported.completions)) {
      for (const c of imported.completions) {
        if (c.date) {
          await this.setCompletion(c.date, c);
        }
      }
    }

    // 2. Import notes
    if (Array.isArray(imported.notes)) {
      for (const n of imported.notes) {
        if (n.date && n.note) {
          await this.saveNote(n.date, n.note, n.tags || []);
        }
      }
    }

    // 3. Import sundayServices & specialEvents
    if (Array.isArray(imported.sundayServices)) {
      for (const s of imported.sundayServices) {
        if (s.date) {
          await this.saveSundayService(s.date, s);
        }
      }
    }
    if (Array.isArray(imported.specialEvents)) {
      for (const ev of imported.specialEvents) {
        if (ev.date) {
          await this.saveSpecialEvent(ev.date, ev);
        }
      }
    }

    // 4. Import images
    if (Array.isArray(imported.images)) {
      for (const img of imported.images) {
        if (img.date) {
          if (Array.isArray(img.images) && img.images.length > 0) {
            for (const item of img.images) {
              if (item && item.dataUrl) {
                await this.addImage(img.date, item.dataUrl, item.filename);
              }
            }
          } else if (img.dataUrl) {
            await this.addImage(img.date, img.dataUrl, img.filename);
          }
        }
      }
    }

    // 5. Import highlights
    if (Array.isArray(imported.highlights)) {
      for (const h of imported.highlights) {
        if (h.id) {
          await this.saveHighlight(h);
        }
      }
    }

    // 6. Import settings
    if (imported.settings && typeof imported.settings === 'object') {
      for (const [key, val] of Object.entries(imported.settings)) {
        this.setSetting(key, val);
      }
    }

    return true;
  }

  async factoryReset() {
    return this.deleteAllData();
  }

  // --- Settings ---
  getSetting(key, defaultValue = null) {
    const val = localStorage.getItem(`setting_${key}`);
    if (val === null) return defaultValue;
    try {
      return JSON.parse(val);
    } catch {
      return val;
    }
  }

  setSetting(key, value) {
    localStorage.setItem(`setting_${key}`, JSON.stringify(value));
  }
}

window.devotionStore = new DevotionStore();
