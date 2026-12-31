package com.lifechurch.dailydevotions;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;

import org.json.JSONObject;

import java.util.Iterator;

public class ReminderBootReceiver extends BroadcastReceiver {

    public static final String PREFS_NAME = "dd_event_reminders";
    public static final String KEY_SCHEDULED_JSON = "scheduled_json";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String action = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(action)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            return;
        }
        reschedulePersistedReminders(context);
    }

    public static void reschedulePersistedReminders(Context context) {
        try {
            SharedPreferences prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            String raw = prefs.getString(KEY_SCHEDULED_JSON, "{}");
            JSONObject map = new JSONObject(raw != null ? raw : "{}");
            JSONObject remaining = new JSONObject();
            AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
            if (am == null) return;

            long now = System.currentTimeMillis();
            Iterator<String> keys = map.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                JSONObject item = map.optJSONObject(key);
                if (item == null) continue;
                long triggerAt = item.optLong("triggerAt", 0L);
                if (triggerAt <= now) continue;

                String title = item.optString("title", "Church Special Event Reminder");
                String body = item.optString("body", "Upcoming Church Special Event");
                int reqCode = key.hashCode() & 0x7fffffff;

                Intent alarmIntent = new Intent(context, EventReminderReceiver.class);
                alarmIntent.putExtra("title", title);
                alarmIntent.putExtra("body", body);
                alarmIntent.putExtra("notifId", reqCode);
                PendingIntent pi = PendingIntent.getBroadcast(
                        context,
                        reqCode,
                        alarmIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                );
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi);
                remaining.put(key, item);
            }
            prefs.edit().putString(KEY_SCHEDULED_JSON, remaining.toString()).apply();
        } catch (Exception ignored) {}
    }
}
