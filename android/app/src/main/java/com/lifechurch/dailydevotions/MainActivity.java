package com.lifechurch.dailydevotions;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

public class MainActivity extends AppCompatActivity {

    private static final String APP_URL = "https://appassets.androidplatform.net/assets/www/index.html";
    private static final String CHANNEL_ID = "daily_devotions_reminders";

    private WebView webView;
    private WebViewAssetLoader assetLoader;
    private ValueCallback<Uri[]> filePathCallback;
    private ActivityResultLauncher<Intent> fileChooserLauncher;
    private ActivityResultLauncher<String> notificationPermissionLauncher;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        createNotificationChannel();
        initNotificationPermissionLauncher();

        webView = new WebView(this);
        webView.setBackgroundColor(0xFF0F172A);
        setContentView(webView);
        applySystemBarTheme("dark");

        assetLoader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        initFileChooserLauncher();
        configureWebView();
        configureBackHandler();
        requestNotificationPermissionIfNeeded();

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState);
        } else {
            webView.loadUrl(APP_URL);
        }
    }

    private void createNotificationChannel() {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID,
                "Daily Devotion Reminders",
                NotificationManager.IMPORTANCE_HIGH
        );
        channel.setDescription("Daily Bible reading reminders and evening nudges");
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(channel);
        }
    }

    private void initNotificationPermissionLauncher() {
        notificationPermissionLauncher = registerForActivityResult(
                new ActivityResultContracts.RequestPermission(),
                isGranted -> {}
        );
    }

    private void requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
            }
        }
    }

    private void applySystemBarTheme(String theme) {
        boolean isLight = "light".equalsIgnoreCase(theme);
        int bgColor = isLight ? 0xFFFFFFFF : 0xFF0F172A;
        Window window = getWindow();
        if (window != null) {
            window.setStatusBarColor(bgColor);
            window.setNavigationBarColor(bgColor);
            WindowInsetsControllerCompat controller = new WindowInsetsControllerCompat(window, window.getDecorView());
            controller.setAppearanceLightStatusBars(isLight);
            controller.setAppearanceLightNavigationBars(isLight);
        }
        if (webView != null) {
            webView.setBackgroundColor(bgColor);
        }
    }

    private void initFileChooserLauncher() {
        fileChooserLauncher = registerForActivityResult(
                new ActivityResultContracts.StartActivityForResult(),
                result -> {
                    if (filePathCallback == null) return;
                    Uri[] results = null;
                    if (result.getResultCode() == RESULT_OK && result.getData() != null) {
                        Intent data = result.getData();
                        if (data.getClipData() != null) {
                            ClipData clip = data.getClipData();
                            List<Uri> uris = new ArrayList<>();
                            for (int i = 0; i < clip.getItemCount(); i++) {
                                Uri u = clip.getItemAt(i).getUri();
                                if (u != null) uris.add(u);
                            }
                            results = uris.toArray(new Uri[0]);
                        } else if (data.getData() != null) {
                            results = new Uri[]{data.getData()};
                        }
                    }
                    filePathCallback.onReceiveValue(results);
                    filePathCallback = null;
                }
        );
    }

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);

        webView.addJavascriptInterface(new AndroidBridge(), "AndroidBridge");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return assetLoader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                if (url.startsWith("https://appassets.androidplatform.net/")) {
                    return false;
                }
                try {
                    Intent external = new Intent(Intent.ACTION_VIEW, request.getUrl());
                    startActivity(external);
                    return true;
                } catch (Exception e) {
                    return false;
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView webView, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;

                String mimeType = "*/*";
                String[] acceptTypes = params.getAcceptTypes();
                if (acceptTypes != null && acceptTypes.length > 0) {
                    String first = acceptTypes[0];
                    if (first != null && first.contains("/")) {
                        mimeType = first;
                    }
                }

                Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType(mimeType);
                if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) {
                    intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                }

                try {
                    fileChooserLauncher.launch(Intent.createChooser(intent, "Select File"));
                    return true;
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
            }
        });
    }

    private void configureBackHandler() {
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (webView == null) {
                    finish();
                    return;
                }
                webView.evaluateJavascript("window._handleAndroidBack ? window._handleAndroidBack() : false", value -> {
                    if ("true".equals(value)) {
                        return;
                    }
                    if (webView.canGoBack()) {
                        webView.goBack();
                    } else {
                        finish();
                    }
                });
            }
        });
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (webView != null) {
            webView.saveState(outState);
        }
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }

    public class AndroidBridge {

        @JavascriptInterface
        public void shareImage(String dataUrl, String filename, String caption) {
            try {
                byte[] bytes = decodeDataUrl(dataUrl);
                String safeName = sanitizeFilename(filename, "scripture-card.png");

                File sharedDir = new File(getCacheDir(), "shared");
                if (!sharedDir.exists()) {
                    sharedDir.mkdirs();
                }
                File outFile = new File(sharedDir, safeName);
                try (FileOutputStream fos = new FileOutputStream(outFile)) {
                    fos.write(bytes);
                }

                Uri contentUri = FileProvider.getUriForFile(
                        MainActivity.this,
                        getPackageName() + ".fileprovider",
                        outFile
                );

                Intent shareIntent = new Intent(Intent.ACTION_SEND);
                shareIntent.setType("image/png");
                shareIntent.putExtra(Intent.EXTRA_STREAM, contentUri);
                if (caption != null && !caption.isEmpty()) {
                    shareIntent.putExtra(Intent.EXTRA_TEXT, caption);
                }
                shareIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);

                Intent chooser = Intent.createChooser(shareIntent, "Share Scripture Card");
                chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivity(chooser);
            } catch (Exception e) {
                runOnUiThread(() ->
                        Toast.makeText(MainActivity.this, "Unable to share image", Toast.LENGTH_SHORT).show()
                );
            }
        }

        @JavascriptInterface
        public void saveFile(String content, String filename, String mimeType) {
            try {
                byte[] bytes = (content != null && content.startsWith("data:"))
                        ? decodeDataUrl(content)
                        : (content != null ? content.getBytes(StandardCharsets.UTF_8) : new byte[0]);
                String safeName = sanitizeFilename(filename, "daily-devotions-export.bin");
                String effectiveMime = (mimeType != null && !mimeType.isEmpty()) ? mimeType : "application/octet-stream";

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    ContentValues values = new ContentValues();
                    values.put(MediaStore.Downloads.DISPLAY_NAME, safeName);
                    values.put(MediaStore.Downloads.MIME_TYPE, effectiveMime);
                    values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);

                    Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                    if (uri != null) {
                        try (OutputStream os = getContentResolver().openOutputStream(uri)) {
                            if (os != null) {
                                os.write(bytes);
                            }
                        }
                    }
                } else {
                    saveToLegacyDownloads(bytes, safeName);
                }

                runOnUiThread(() ->
                        Toast.makeText(MainActivity.this, "Saved to Downloads: " + safeName, Toast.LENGTH_SHORT).show()
                );
            } catch (Exception e) {
                runOnUiThread(() ->
                        Toast.makeText(MainActivity.this, "Failed to save file", Toast.LENGTH_SHORT).show()
                );
            }
        }

        @SuppressWarnings("deprecation")
        private void saveToLegacyDownloads(byte[] bytes, String safeName) throws Exception {
            File downloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
            if (!downloads.exists()) {
                downloads.mkdirs();
            }
            File outFile = new File(downloads, safeName);
            try (FileOutputStream fos = new FileOutputStream(outFile)) {
                fos.write(bytes);
            }
        }

        @JavascriptInterface
        public void setTheme(String theme) {
            runOnUiThread(() -> applySystemBarTheme(theme));
        }

        @JavascriptInterface
        public void showNotification(String title, String body) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                    && ContextCompat.checkSelfPermission(MainActivity.this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                return;
            }
            Intent tapIntent = new Intent(MainActivity.this, MainActivity.class);
            tapIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pendingIntent = PendingIntent.getActivity(
                    MainActivity.this,
                    0,
                    tapIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );

            NotificationCompat.Builder builder = new NotificationCompat.Builder(MainActivity.this, CHANNEL_ID)
                    .setSmallIcon(R.mipmap.ic_launcher)
                    .setContentTitle((title != null && !title.isEmpty()) ? title : "Daily Devotions")
                    .setContentText((body != null && !body.isEmpty()) ? body : "Time for your daily Bible reading!")
                    .setPriority(NotificationCompat.PRIORITY_HIGH)
                    .setAutoCancel(true)
                    .setContentIntent(pendingIntent);

            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) {
                nm.notify((int) (System.currentTimeMillis() & 0xFFFFFFF), builder.build());
            }
        }

        @JavascriptInterface
        public void scheduleEventReminder(String key, long triggerAtMillis, String title, String body) {
            if (key == null || key.isEmpty() || triggerAtMillis <= System.currentTimeMillis()) return;
            try {
                AlarmManager am = (AlarmManager) getSystemService(Context.ALARM_SERVICE);
                if (am == null) return;
                String safeTitle = title != null ? title : "Church Special Event Reminder";
                String safeBody = body != null ? body : "Upcoming Church Special Event";
                int reqCode = key.hashCode() & 0x7fffffff;
                Intent intent = new Intent(MainActivity.this, EventReminderReceiver.class);
                intent.putExtra("title", safeTitle);
                intent.putExtra("body", safeBody);
                intent.putExtra("notifId", reqCode);
                PendingIntent pi = PendingIntent.getBroadcast(
                        MainActivity.this,
                        reqCode,
                        intent,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                );
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMillis, pi);

                SharedPreferences prefs = getSharedPreferences(ReminderBootReceiver.PREFS_NAME, Context.MODE_PRIVATE);
                JSONObject map = new JSONObject(prefs.getString(ReminderBootReceiver.KEY_SCHEDULED_JSON, "{}"));
                JSONObject entry = new JSONObject();
                entry.put("triggerAt", triggerAtMillis);
                entry.put("title", safeTitle);
                entry.put("body", safeBody);
                map.put(key, entry);
                prefs.edit().putString(ReminderBootReceiver.KEY_SCHEDULED_JSON, map.toString()).apply();
            } catch (Exception ignored) {}
        }

        @JavascriptInterface
        public void cancelEventReminder(String key) {
            if (key == null || key.isEmpty()) return;
            try {
                AlarmManager am = (AlarmManager) getSystemService(Context.ALARM_SERVICE);
                if (am == null) return;
                int reqCode = key.hashCode() & 0x7fffffff;
                Intent intent = new Intent(MainActivity.this, EventReminderReceiver.class);
                PendingIntent pi = PendingIntent.getBroadcast(
                        MainActivity.this,
                        reqCode,
                        intent,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                );
                am.cancel(pi);
                pi.cancel();

                SharedPreferences prefs = getSharedPreferences(ReminderBootReceiver.PREFS_NAME, Context.MODE_PRIVATE);
                JSONObject map = new JSONObject(prefs.getString(ReminderBootReceiver.KEY_SCHEDULED_JSON, "{}"));
                if (map.has(key)) {
                    map.remove(key);
                    prefs.edit().putString(ReminderBootReceiver.KEY_SCHEDULED_JSON, map.toString()).apply();
                }
            } catch (Exception ignored) {}
        }

        private byte[] decodeDataUrl(String dataUrl) {
            int commaIdx = dataUrl.indexOf(',');
            String b64 = (commaIdx >= 0) ? dataUrl.substring(commaIdx + 1) : dataUrl;
            return Base64.decode(b64, Base64.DEFAULT);
        }

        private String sanitizeFilename(String filename, String fallback) {
            if (filename == null || filename.trim().isEmpty()) return fallback;
            return filename.replaceAll("[^a-zA-Z0-9._-]", "_");
        }
    }
}
