/**
 * alarm-service.js
 * Manages daily devotion alarms, snooze options, Web Audio tone synthesizers,
 * and automatic 7:00 PM & 9:00 PM reminder push notifications.
 */

class AlarmService {
  constructor() {
    this.audioCtx = null;
    this.timerInterval = null;
    this.alarmActive = false;
    this.onAlarmTriggeredCallback = null;
    this.onReminderTriggeredCallback = null;
    this.onEventReminderTriggeredCallback = null;

    // Load preferences
    this.enabled = window.devotionStore.getSetting('alarm_enabled', true);
    this.alarmTime = window.devotionStore.getSetting('alarm_time', '07:00');
    this.alarmTone = window.devotionStore.getSetting('alarm_tone', 'cathedral');
    this.snoozeMinutes = window.devotionStore.getSetting('snooze_minutes', 10);
    this.snoozeUntil = window.devotionStore.getSetting('snooze_until', null);

    // Evening reminders: default enabled
    this.eveningRemindersEnabled = window.devotionStore.getSetting('evening_reminders_enabled', true);

    // Track reminders fired today
    this.lastFiredAlarmDate = window.devotionStore.getSetting('last_fired_alarm_date', null);
    this.last7pmDate = window.devotionStore.getSetting('last_7pm_date', null);
    this.last9pmDate = window.devotionStore.getSetting('last_9pm_date', null);

    this.init();
  }

  init() {
    this.requestNotificationPermissionQuietly();

    // Start background checker every 10 seconds
    if (this.timerInterval) clearInterval(this.timerInterval);
    this.timerInterval = setInterval(() => this.checkSchedule(), 10000);

    // Also check on visibility change (when user returns to app)
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') {
        this.checkSchedule();
      }
    });

    // Sync any upcoming Church Special Event reminders to Android native AlarmManager
    this.syncAndroidEventReminders();
  }

  async requestNotificationPermission() {
    if (!('Notification' in window)) return 'unsupported';
    try {
      const perm = await Notification.requestPermission();
      return perm;
    } catch (e) {
      return 'denied';
    }
  }

  requestNotificationPermissionQuietly() {
    if ('Notification' in window && Notification.permission === 'default') {
      // Don't pop up immediately, wait for user gesture or settings button
    }
  }

  getAudioContext() {
    if (!this.audioCtx) {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (AudioContextClass) {
        this.audioCtx = new AudioContextClass();
      }
    }
    if (this.audioCtx && this.audioCtx.state === 'suspended') {
      this.audioCtx.resume();
    }
    return this.audioCtx;
  }

  /**
   * Synthesize beautiful chime, harp, bell, or fanfare via Web Audio API
   */
  playTone(toneName = null, durationSec = 3.5) {
    const tone = toneName || this.alarmTone;
    const ctx = this.getAudioContext();
    if (!ctx) return;

    const now = ctx.currentTime;

    if (tone === 'cathedral' || tone === 'chime') {
      // Resonant Cathedral Bell Chime (C4 - G4 - E4 - C5 progression)
      const freqs = [523.25, 659.25, 783.99, 1046.50];
      freqs.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(freq, now + idx * 0.45);

        gain.gain.setValueAtTime(0, now + idx * 0.45);
        gain.gain.linearRampToValueAtTime(0.25, now + idx * 0.45 + 0.05);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.45 + 2.0);

        osc.connect(gain);
        gain.connect(ctx.destination);

        osc.start(now + idx * 0.45);
        osc.stop(now + idx * 0.45 + 2.1);
      });
    } else if (tone === 'harp') {
      // Arpeggiated morning harp
      const freqs = [392.0, 523.25, 659.25, 783.99, 987.77, 1046.50];
      freqs.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(freq, now + idx * 0.18);

        gain.gain.setValueAtTime(0, now + idx * 0.18);
        gain.gain.linearRampToValueAtTime(0.3, now + idx * 0.18 + 0.04);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.18 + 1.6);

        osc.connect(gain);
        gain.connect(ctx.destination);

        osc.start(now + idx * 0.18);
        osc.stop(now + idx * 0.18 + 1.7);
      });
    } else if (tone === 'gentle') {
      // Gentle meditation bowl harmonic
      const baseFreq = 432; // A=432Hz warmth
      [1, 2, 3, 4.2].forEach((mult, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(baseFreq * mult, now);

        const amp = 0.28 / (idx + 1);
        gain.gain.setValueAtTime(0, now);
        gain.gain.linearRampToValueAtTime(amp, now + 0.15);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 3.0);

        osc.connect(gain);
        gain.connect(ctx.destination);

        osc.start(now);
        osc.stop(now + 3.1);
      });
    } else {
      // Default warm chime
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(880, now);
      gain.gain.setValueAtTime(0.3, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 2.0);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 2.0);
    }
  }

  showNotification(title, body, tag = 'devotion-alert') {
    if ('Notification' in window && Notification.permission === 'granted') {
      try {
        if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
          navigator.serviceWorker.controller.postMessage({
            type: 'SHOW_NOTIFICATION',
            title,
            body,
            tag
          });
        } else {
          new Notification(title, {
            body,
            icon: './icons/icon-192.png',
            tag
          });
        }
      } catch (e) {
        console.warn('System notification error:', e);
      }
    }
    if (window.AndroidBridge && typeof window.AndroidBridge.showNotification === 'function') {
      try {
        window.AndroidBridge.showNotification(title, body);
      } catch (e) {
        console.warn('Android notification error:', e);
      }
    }
  }

  /**
   * Main scheduler check loop
   */
  async checkSchedule() {
    const now = new Date();
    const dateStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
    const hours = now.getHours();
    const minutes = now.getMinutes();
    const timeStr = `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`;

    // 1. Check Snooze
    if (this.snoozeUntil && Date.now() >= this.snoozeUntil) {
      this.clearSnooze();
      this.triggerAlarm('Snoozed Devotion Alarm', 'Your snoozed time is up! Ready to spend time in God’s Word?');
      return;
    }

    // 2. Check Daily Preferred Alarm
    if (this.enabled && this.alarmTime === timeStr && this.lastFiredAlarmDate !== dateStr) {
      this.lastFiredAlarmDate = dateStr;
      window.devotionStore.setSetting('last_fired_alarm_date', dateStr);
      this.triggerAlarm('Daily Devotion Alarm', 'Good morning! It is time for today’s scripture reading.');
      return;
    }

    // 3. Check 7:00 PM Automatic Reminder (19:00)
    // Requirement 5: "automatic push notification reminders set at 7:00 PM and 9:00 PM if the daily devotion for the day has not been completed yet."
    if (this.eveningRemindersEnabled && hours === 19 && this.last7pmDate !== dateStr) {
      const todayCompletion = await window.devotionStore.getCompletion(dateStr);
      if (!todayCompletion || !todayCompletion.completed) {
        this.last7pmDate = dateStr;
        window.devotionStore.setSetting('last_7pm_date', dateStr);
        this.triggerReminder(
          '7:00 PM Devotion Reminder',
          'You haven’t completed today’s devotion yet! Take 10 minutes to reflect on Scripture tonight.',
          '7pm'
        );
      }
    }

    // 4. Check 9:00 PM Automatic Reminder (21:00)
    if (this.eveningRemindersEnabled && hours === 21 && this.last9pmDate !== dateStr) {
      const todayCompletion = await window.devotionStore.getCompletion(dateStr);
      if (!todayCompletion || !todayCompletion.completed) {
        this.last9pmDate = dateStr;
        window.devotionStore.setSetting('last_9pm_date', dateStr);
        this.triggerReminder(
          '9:00 PM Night Reminder',
          'Keep your devotion streak alive! Complete today’s reading before winding down for sleep.',
          '9pm'
        );
      }
    }

    // 5. Check Church Special Event Reminders
    await this.checkEventReminders(now);
  }

  _formatTime12h(hhmm) {
    if (!hhmm || !hhmm.includes(':')) return '';
    const [hStr, mStr] = hhmm.split(':');
    let h = parseInt(hStr, 10);
    const m = parseInt(mStr, 10) || 0;
    if (Number.isNaN(h)) return '';
    const ampm = h >= 12 ? 'PM' : 'AM';
    h = h % 12;
    if (h === 0) h = 12;
    return `${h}:${String(m).padStart(2, '0')} ${ampm}`;
  }

  computeEventReminderTriggers(ev) {
    if (!ev || !ev.date || !ev.reminderEnabled) return [];
    const offsets = Array.isArray(ev.reminderOffsets) ? ev.reminderOffsets : [];
    if (offsets.length === 0) return [];

    const dateParts = ev.date.split('-');
    const y = parseInt(dateParts[0], 10);
    const m = parseInt(dateParts[1], 10);
    const d = parseInt(dateParts[2], 10);
    if (!y || !m || !d) return [];

    const timeStr = (ev.eventTime && ev.eventTime.includes(':')) ? ev.eventTime : '09:00';
    const [hhRaw, mmRaw] = timeStr.split(':');
    const hh = parseInt(hhRaw, 10);
    const mm = parseInt(mmRaw, 10);
    const eventHour = Number.isNaN(hh) ? 9 : hh;
    const eventMin = Number.isNaN(mm) ? 0 : mm;

    const eventDateTime = new Date(y, m - 1, d, eventHour, eventMin, 0, 0);
    const eventTitle = ev.eventName || ev.title || 'Church Special Event';
    const prettyTime = this._formatTime12h(`${String(eventHour).padStart(2, '0')}:${String(eventMin).padStart(2, '0')}`);

    const triggers = [];
    offsets.forEach((rawOffset) => {
      const offset = String(rawOffset);
      let triggerTime;
      let offsetLabel;

      if (offset === 'morning') {
        triggerTime = new Date(y, m - 1, d, 8, 0, 0, 0);
        offsetLabel = `Today at ${prettyTime}`;
      } else {
        const minsBefore = parseInt(offset, 10);
        if (Number.isNaN(minsBefore)) return;
        triggerTime = new Date(eventDateTime.getTime() - minsBefore * 60 * 1000);
        if (minsBefore === 0) {
          offsetLabel = 'Starting now!';
        } else if (minsBefore === 15) {
          offsetLabel = 'Starts in 15 minutes';
        } else if (minsBefore === 60) {
          offsetLabel = 'Starts in 1 hour';
        } else if (minsBefore === 1440) {
          offsetLabel = `Tomorrow at ${prettyTime}`;
        } else {
          offsetLabel = `Starts at ${prettyTime}`;
        }
      }

      const fireKey = `event_rem_${ev.date}_${timeStr}_${offset}`;
      const title = `🌟 Reminder: ${eventTitle}`;
      const body = ev.title && ev.eventName
        ? `${offsetLabel} • ${ev.title}`
        : `${offsetLabel}${ev.speaker ? ' • ' + ev.speaker : ''}`;

      triggers.push({
        fireKey,
        offset,
        triggerTime,
        eventDateTime,
        title,
        body
      });
    });

    return triggers;
  }

  async checkEventReminders(customNow = null) {
    if (!window.devotionStore || typeof window.devotionStore.getAllSpecialEvents !== 'function') {
      return [];
    }
    const now = (customNow instanceof Date) ? customNow : new Date();
    const nowMs = now.getTime();
    const events = await window.devotionStore.getAllSpecialEvents();
    const firedMap = Object.assign({}, window.devotionStore.getSetting('fired_event_reminders', {}) || {});
    const firedList = [];
    let modified = false;

    for (const ev of events || []) {
      const triggers = this.computeEventReminderTriggers(ev);
      for (const trig of triggers) {
        const trigMs = trig.triggerTime.getTime();
        const maxWindowMs = Math.min(
          trig.eventDateTime.getTime() + 15 * 60 * 1000,
          trigMs + 24 * 60 * 60 * 1000
        );
        if (nowMs >= trigMs && nowMs <= maxWindowMs && !firedMap[trig.fireKey]) {
          firedMap[trig.fireKey] = now.toISOString();
          modified = true;
          this.triggerEventReminder(ev, trig.title, trig.body, trig.fireKey);
          firedList.push({
            event: ev,
            title: trig.title,
            message: trig.body,
            fireKey: trig.fireKey
          });
        }
      }
    }

    if (modified) {
      window.devotionStore.setSetting('fired_event_reminders', firedMap);
    }
    return firedList;
  }

  triggerEventReminder(ev, title, message, fireKey) {
    this.playTone('harp', 2.0);
    this.showNotification(title, message, fireKey || 'event-reminder');
    if (this.onEventReminderTriggeredCallback) {
      this.onEventReminderTriggeredCallback({ event: ev, title, message, fireKey });
    }
  }

  async syncAndroidEventReminders() {
    if (!window.AndroidBridge || typeof window.AndroidBridge.scheduleEventReminder !== 'function') {
      return;
    }
    if (!window.devotionStore || typeof window.devotionStore.getAllSpecialEvents !== 'function') {
      return;
    }
    try {
      const prevKeys = window.devotionStore.getSetting('android_scheduled_event_keys', []) || [];
      if (typeof window.AndroidBridge.cancelEventReminder === 'function') {
        prevKeys.forEach(k => {
          try { window.AndroidBridge.cancelEventReminder(k); } catch (e) {}
        });
      }

      const nowMs = Date.now();
      const events = await window.devotionStore.getAllSpecialEvents();
      const nextKeys = [];
      for (const ev of events || []) {
        const triggers = this.computeEventReminderTriggers(ev);
        for (const trig of triggers) {
          const trigMs = trig.triggerTime.getTime();
          if (trigMs > nowMs) {
            window.AndroidBridge.scheduleEventReminder(trig.fireKey, trigMs, trig.title, trig.body);
            nextKeys.push(trig.fireKey);
          }
        }
      }
      window.devotionStore.setSetting('android_scheduled_event_keys', nextKeys);
    } catch (err) {
      console.warn('Error syncing Android event reminders:', err);
    }
  }

  triggerAlarm(title, message) {
    this.alarmActive = true;
    this.playTone();
    this.showNotification(title, message, 'alarm');

    if (this.onAlarmTriggeredCallback) {
      this.onAlarmTriggeredCallback({ title, message });
    }
  }

  triggerReminder(title, message, reminderType) {
    this.playTone('gentle');
    this.showNotification(title, message, `reminder-${reminderType}`);

    if (this.onReminderTriggeredCallback) {
      this.onReminderTriggeredCallback({ title, message, reminderType });
    }
  }

  /**
   * Snooze the alarm for given minutes or to a custom time
   */
  snooze(minutes = null, customDate = null) {
    let targetMs;
    if (customDate instanceof Date) {
      targetMs = customDate.getTime();
    } else {
      const mins = minutes || this.snoozeMinutes || 10;
      targetMs = Date.now() + (mins * 60 * 1000);
    }

    this.snoozeUntil = targetMs;
    this.alarmActive = false;
    window.devotionStore.setSetting('snooze_until', targetMs);

    const untilTime = new Date(targetMs).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    return untilTime;
  }

  isSnoozed() {
    return Boolean(this.snoozeUntil && Date.now() < this.snoozeUntil);
  }

  getFormattedSnoozeTime() {
    if (!this.isSnoozed()) return null;
    return new Date(this.snoozeUntil).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  clearSnooze() {
    this.snoozeUntil = null;
    window.devotionStore.setSetting('snooze_until', null);
  }

  dismissAlarm() {
    this.alarmActive = false;
    this.clearSnooze();
  }

  setAlarmSettings(enabled, time, tone, snoozeMins, eveningReminders) {
    this.enabled = enabled;
    this.alarmTime = time;
    this.alarmTone = tone;
    this.snoozeMinutes = snoozeMins;
    this.eveningRemindersEnabled = eveningReminders;

    window.devotionStore.setSetting('alarm_enabled', enabled);
    window.devotionStore.setSetting('alarm_time', time);
    window.devotionStore.setSetting('alarm_tone', tone);
    window.devotionStore.setSetting('snooze_minutes', snoozeMins);
    window.devotionStore.setSetting('evening_reminders_enabled', eveningReminders);
  }
}

window.alarmService = new AlarmService();
