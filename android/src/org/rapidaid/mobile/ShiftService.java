package org.rapidaid.mobile;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.webkit.CookieManager;
import android.widget.Toast;
import org.json.JSONObject;
import org.json.JSONException;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

public final class ShiftService extends Service {
    private static final String SHIFT = "facility-shift", ALERTS = "facility-alerts";
    private static final int ON_DUTY = 1;
    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private NotificationManager notifications;
    private int facilityId;
    private boolean started;
    private String status;
    private volatile boolean stopped;

    @Override public void onCreate() {
        super.onCreate();
        notifications = getSystemService(NotificationManager.class);
        notifications.createNotificationChannel(new NotificationChannel(SHIFT, "Shift status", NotificationManager.IMPORTANCE_LOW));
        notifications.createNotificationChannel(new NotificationChannel(ALERTS, "Assigned incidents", NotificationManager.IMPORTANCE_HIGH));
    }

    private PendingIntent inbox() {
        Intent open = new Intent(this, PortalActivity.class).setAction("org.rapidaid.OPEN_INBOX");
        open.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private Notification shiftNotice(String message) {
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, ShiftService.class).setAction("STOP"),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, SHIFT).setSmallIcon(AppConfig.NOTICE_ICON)
            .setContentTitle("Rapid AID Facility").setContentText(message).setOngoing(true)
            .setContentIntent(inbox()).setOnlyAlertOnce(true)
            .addAction(new Notification.Action.Builder(null, "Stop shift", stop).build()).build();
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        if (intent != null && "STOP".equals(intent.getAction())) {
            getSharedPreferences("shift", 0).edit().putBoolean("paused", true).apply();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!started) {
            startForeground(ON_DUTY, shiftNotice("Connecting to the facility inbox…"));
            started = true;
            worker.execute(this::poll);
        }
        return START_STICKY;
    }

    private void endShift(String message) {
        main.post(() -> {
            if (stopped) return;
            Toast.makeText(this, message, Toast.LENGTH_LONG).show();
            stopSelf();
        });
    }

    private void status(String message) {
        if (!stopped && !message.equals(status)) {
            status = message;
            notifications.notify(ON_DUTY, shiftNotice(message));
        }
    }

    private void poll() {
        HttpURLConnection connection = null;
        int retrySeconds = 1;
        try {
            String cookie = CookieManager.getInstance().getCookie(AppConfig.ORIGIN);
            if (cookie == null) { endShift("Sign in to an approved facility to start a shift."); return; }
            int after = getSharedPreferences("shift", 0).getInt("report-" + facilityId, 0);
            String endpoint = "/api/facilities/notifications?wait=16&account=" + facilityId + "&after=" + after;
            connection = (HttpURLConnection) new URL(AppConfig.ORIGIN + endpoint).openConnection();
            connection.setConnectTimeout(4500);
            connection.setReadTimeout(24000);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestProperty("Cookie", cookie);
            int code = connection.getResponseCode();
            if (!cookie.equals(CookieManager.getInstance().getCookie(AppConfig.ORIGIN))) return;
            if (code == 401 || code == 403) { endShift("Shift ended. Sign in to an approved facility."); return; }
            if (code != 200) throw new IOException("Inbox unavailable");
            JSONObject cursor;
            try (BufferedReader body = new BufferedReader(new InputStreamReader(connection.getInputStream(), "UTF-8"))) {
                cursor = new JSONObject(body.readLine());
            }
            if (stopped) return;
            int account = cursor.getInt("facility_id");
            if (!cookie.equals(CookieManager.getInstance().getCookie(AppConfig.ORIGIN))) return;
            facilityId = account;
            int delivered = getSharedPreferences("shift", 0).getInt("report-" + account, 0);
            org.json.JSONArray reports = cursor.getJSONArray("report_ids");
            org.json.JSONArray details = cursor.optJSONArray("reports");
            for (int i = 0; i < reports.length() && !stopped; i++) {
                int id = reports.getInt(i);
                String summary = "Report #" + id + " · Open the incident inbox for details.";
                if (details != null && i < details.length()) {
                    JSONObject detail = details.getJSONObject(i);
                    String name = detail.optString("reporter_name", "");
                    String age = detail.isNull("reporter_age") ? "" : ", age " + detail.optInt("reporter_age");
                    summary = name + age + " · " + detail.optString("description", "");
                }
                if (id <= delivered) continue;
                Notification alert = new Notification.Builder(this, ALERTS).setSmallIcon(AppConfig.NOTICE_ICON)
                    .setContentTitle("New Rapid AID assignment #" + id).setContentText(summary)
                    .setStyle(new Notification.BigTextStyle().bigText(summary))
                    .setContentIntent(inbox()).setAutoCancel(true).setOnlyAlertOnce(true)
                    .setVisibility(Notification.VISIBILITY_PRIVATE).build();
                notifications.notify("facility-" + account, id, alert);
                getSharedPreferences("shift", 0).edit().putInt("report-" + account, id).apply();
            }
            status("On shift · listening for assigned incidents");
        } catch (IOException | JSONException e) {
            retrySeconds = 4;
            status("Waiting for the Rapid AID server");
        } finally {
            if (connection != null) connection.disconnect();
            if (!stopped && !worker.isShutdown()) {
                try { worker.schedule(this::poll, retrySeconds, TimeUnit.SECONDS); }
                catch (java.util.concurrent.RejectedExecutionException ignored) { }
            }
        }
    }

    @Override public void onTimeout(int startId, int type) { stopSelf(); }
    @Override public IBinder onBind(Intent intent) { return null; }
    @Override public void onDestroy() {
        stopped = true;
        worker.shutdownNow();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
