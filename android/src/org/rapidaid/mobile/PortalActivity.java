package org.rapidaid.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

public final class PortalActivity extends Activity {
    private static final int PHOTO = 1, ALERT_PERMISSION = 2;
    private WebView web;
    private ReportLocation reportLocation;
    private LinearLayout offline;
    private ValueCallback<Uri[]> fileCallback;
    private boolean takingPhoto, resumed, pendingAutoStart, officeSession;
    private String retryUrl;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        boolean night = (getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK) == android.content.res.Configuration.UI_MODE_NIGHT_YES;
        int background = Color.parseColor(night ? "#101b18" : "#f6f7f2");
        root.setBackgroundColor(background);
        if (Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars()
                    | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return insets;
            });
        }
        if (AppConfig.FACILITY) {
            Button alerts = new Button(this);
            alerts.setText("Shift alerts");
            alerts.setAllCaps(false);
            alerts.setOnClickListener(v -> showShiftOptions());
            root.addView(alerts, -1, -2);
        }

        web = new WebView(this);
        web.setBackgroundColor(background);
        if (!AppConfig.FACILITY) reportLocation = new ReportLocation(this, web);
        web.getSettings().setUserAgentString(web.getSettings().getUserAgentString() + " RapidAidAndroid/2");
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (local(uri)) return false;
                if (request.isForMainFrame() && "rapidaid".equals(uri.getScheme()) && view.getUrl() != null && local(Uri.parse(view.getUrl()))) {
                    if (!AppConfig.FACILITY && "location".equals(uri.getHost())) {
                        reportLocation.request(uri.getQueryParameter("id"));
                    } else if ("office".equals(uri.getHost())) {
                        officeSession = "/start".equals(uri.getPath());
                    } else if (AppConfig.FACILITY && "alerts".equals(uri.getHost())) {
                        if ("/enable".equals(uri.getPath())) {
                            pendingAutoStart = true;
                            autoStartShift();
                        } else if ("/stop".equals(uri.getPath())) {
                            pendingAutoStart = false;
                            stopService(new Intent(PortalActivity.this, ShiftService.class));
                        }
                    }
                    return true;
                }
                if (request.isForMainFrame() && request.hasGesture() && "tel".equals(uri.getScheme())) {
                    try { startActivity(new Intent(Intent.ACTION_DIAL, uri)); }
                    catch (ActivityNotFoundException ignored) { toast("No dialer is available."); }
                    return true;
                }
                if (request.isForMainFrame() && request.hasGesture() && "https".equals(uri.getScheme())) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                    catch (ActivityNotFoundException ignored) { toast("No browser is available."); }
                }
                return true;
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    android.util.Log.w("RapidAid", "Portal navigation failed (" + e.getErrorCode() + "): " + e.getDescription());
                    showOffline(r.getUrl());
                }
            }
            @Override public void onReceivedHttpError(WebView view, WebResourceRequest r, WebResourceResponse response) {
                if (r.isForMainFrame() && response.getStatusCode() >= 500) {
                    android.util.Log.w("RapidAid", "Portal returned HTTP " + response.getStatusCode());
                    showOffline(r.getUrl());
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (AppConfig.FACILITY || view.getUrl() == null || !local(Uri.parse(view.getUrl()))) return false;
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                takingPhoto = params.isCaptureEnabled();
                Intent intent;
                if (takingPhoto) {
                    Uri uri = CaptureProvider.uri(PortalActivity.this);
                    intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                    intent.putExtra(MediaStore.EXTRA_OUTPUT, uri);
                    intent.setClipData(ClipData.newRawUri("Profile photo", uri));
                    intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                } else {
                    intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE);
                    intent.setType("image/*");
                    intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"image/jpeg", "image/png", "image/webp"});
                }
                try { startActivityForResult(intent, PHOTO); }
                catch (ActivityNotFoundException e) {
                    callback.onReceiveValue(null); fileCallback = null;
                    toast("No camera or image picker is available.");
                }
                return true;
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        offline = new LinearLayout(this);
        offline.setOrientation(LinearLayout.VERTICAL);
        offline.setGravity(Gravity.CENTER);
        int pad = Math.round(24 * getResources().getDisplayMetrics().density);
        offline.setPadding(pad, pad, pad, pad);
        TextView hint = new TextView(this);
        hint.setText("Cannot reach Rapid AID at " + AppConfig.ORIGIN + ". Check your internet connection and try again.");
        hint.setTextSize(18);
        offline.addView(hint);
        Button retry = new Button(this);
        retry.setText("Retry connection");
        retry.setOnClickListener(v -> open(retryUrl));
        offline.addView(retry);
        offline.setVisibility(View.GONE);
        root.addView(offline, -1, -1);
        setContentView(root);
        if (state == null || web.restoreState(state) == null) open(entry(getIntent()));
    }

    private boolean local(Uri uri) {
        Uri origin = Uri.parse(AppConfig.ORIGIN);
        return origin.getScheme().equals(uri.getScheme()) && origin.getEncodedAuthority().equals(uri.getEncodedAuthority());
    }

    private String entry(Intent intent) {
        if (AppConfig.FACILITY && "org.rapidaid.OPEN_INBOX".equals(intent.getAction())) {
            return AppConfig.ORIGIN + "/facilities/sign-in";
        }
        return AppConfig.ORIGIN + AppConfig.PATH;
    }

    private void open(String url) {
        offline.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl(url == null ? entry(getIntent()) : url);
    }

    private void showOffline(Uri uri) {
        retryUrl = local(uri) ? uri.toString() : entry(getIntent());
        web.setVisibility(View.GONE);
        offline.setVisibility(View.VISIBLE);
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if ("org.rapidaid.OPEN_INBOX".equals(intent.getAction())) open(entry(intent));
    }

    private void showShiftOptions() {
        new AlertDialog.Builder(this).setTitle("Facility shift alerts")
            .setMessage("Sign in to an approved facility first. During a shift this phone checks for new assignments over the network, including while the app is in the background.")
            .setPositiveButton("Start shift", (d, w) -> {
                getSharedPreferences("shift", 0).edit().putBoolean("paused", false).apply();
                enableAlerts();
            }).setNegativeButton("Stop shift", (d, w) -> {
                getSharedPreferences("shift", 0).edit().putBoolean("paused", true).apply();
                stopService(new Intent(this, ShiftService.class));
            })
            .setNeutralButton("Close", null).show();
    }

    private void enableAlerts() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            if (getPreferences(0).getBoolean("alertPermissionAsked", false) &&
                !shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)) {
                notificationSettings();
                return;
            }
            getPreferences(0).edit().putBoolean("alertPermissionAsked", true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ALERT_PERMISSION);
        } else startShift();
    }

    private void autoStartShift() {
        if (!resumed || !pendingAutoStart) return;
        pendingAutoStart = false;
        if (getSharedPreferences("shift", 0).getBoolean("paused", false)) return;
        boolean asked = getPreferences(0).getBoolean("alertPermissionAsked", false);
        android.app.NotificationManager manager = getSystemService(android.app.NotificationManager.class);
        if (manager.areNotificationsEnabled() || !asked) enableAlerts();
    }

    private void notificationSettings() {
        startActivity(new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName()));
    }

    private void startShift() {
        android.app.NotificationManager manager = getSystemService(android.app.NotificationManager.class);
        android.app.NotificationChannel alerts = manager.getNotificationChannel("facility-alerts");
        if (!manager.areNotificationsEnabled() || (alerts != null && alerts.getImportance() == android.app.NotificationManager.IMPORTANCE_NONE)) {
            notificationSettings();
            return;
        }
        startForegroundService(new Intent(this, ShiftService.class));
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == ReportLocation.PERMISSION && reportLocation != null) reportLocation.locate();
        if (code == ALERT_PERMISSION && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) startShift();
        else if (code == ALERT_PERMISSION) toast("Shift alerts need notification permission.");
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == ReportLocation.LOCATION_SETTINGS && reportLocation != null) {
            reportLocation.returnedFromSettings();
            return;
        }
        if (code != PHOTO || fileCallback == null) return;
        Uri uri = null;
        if (result == RESULT_OK) {
            if (takingPhoto) uri = CaptureProvider.uri(this);
            else if (data != null && data.getData() != null && "content".equals(data.getData().getScheme())
                     && !(getPackageName() + ".capture").equals(data.getData().getAuthority())) uri = data.getData();
        }
        fileCallback.onReceiveValue(uri == null ? null : new Uri[]{uri});
        fileCallback = null;
    }

    @Override public void onBackPressed() {
        if (offline.getVisibility() == View.VISIBLE) super.onBackPressed();
        else if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override protected void onSaveInstanceState(Bundle state) { super.onSaveInstanceState(state); web.saveState(state); }
    @Override protected void onResume() { super.onResume(); resumed = true; autoStartShift(); }
    @Override protected void onPause() { resumed = false; super.onPause(); CookieManager.getInstance().flush(); }
    @Override protected void onDestroy() {
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        if (officeSession && !isChangingConfigurations()) {
            CookieManager.getInstance().setCookie(AppConfig.ORIGIN, "rapid_aid_staff_session=; Max-Age=0; Path=/");
            CookieManager.getInstance().flush();
        }
        if (reportLocation != null) reportLocation.cancel();
        web.destroy();
        super.onDestroy();
    }

    private void toast(String message) { Toast.makeText(this, message, Toast.LENGTH_LONG).show(); }
}
