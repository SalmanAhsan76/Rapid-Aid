package org.rapidaid.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.webkit.WebMessage;
import android.webkit.WebView;
import org.json.JSONObject;
import org.json.JSONException;

/** Request a foreground fix only when the reporter taps Use my location. */
final class ReportLocation implements LocationListener {
    static final int PERMISSION = 3, LOCATION_SETTINGS = 4;
    private final Activity activity;
    private final WebView web;
    private final LocationManager manager;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable timeout = () -> finish("unavailable", null);
    private String requestId;

    ReportLocation(Activity activity, WebView web) {
        this.activity = activity;
        this.web = web;
        manager = activity.getSystemService(LocationManager.class);
    }

    void request(String id) {
        if (id == null || !id.matches("[a-zA-Z0-9-]{1,64}")) return;
        if (requestId != null) finish("unavailable", null);
        requestId = id;
        if (!allowed()) {
            activity.requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION}, PERMISSION);
        } else locate();
    }

    private boolean allowed() {
        return activity.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || activity.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    void locate() {
        if (requestId == null) return;
        if (!allowed()) { finish("blocked", null); return; }
        if (!manager.isProviderEnabled(LocationManager.GPS_PROVIDER)
                && !manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
            new android.app.AlertDialog.Builder(activity)
                .setTitle("Turn on device location")
                .setMessage("Turn on location services to use your current location for the emergency report.")
                .setPositiveButton("Open settings", (dialog, which) -> {
                    try {
                        activity.startActivityForResult(new android.content.Intent(android.provider.Settings.ACTION_LOCATION_SOURCE_SETTINGS), LOCATION_SETTINGS);
                    } catch (android.content.ActivityNotFoundException e) {
                        finish("unavailable", null);
                    }
                })
                .setNegativeButton("Cancel", (dialog, which) -> finish("unavailable", null))
                .setOnCancelListener(dialog -> finish("unavailable", null))
                .show();
            return;
        }
        boolean listening = false;
        for (String provider : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}) {
            try {
                if (!manager.isProviderEnabled(provider)) continue;
                Location last = manager.getLastKnownLocation(provider);
                if (last != null && SystemClock.elapsedRealtimeNanos() - last.getElapsedRealtimeNanos() < 30000000000L) {
                    finish("ready", last);
                    return;
                }
                manager.requestLocationUpdates(provider, 0L, 0f, this, Looper.getMainLooper());
                listening = true;
            } catch (SecurityException | IllegalArgumentException ignored) { }
        }
        if (listening) handler.postDelayed(timeout, 20000);
        else finish("unavailable", null);
    }

    void returnedFromSettings() {
        if (manager.isProviderEnabled(LocationManager.GPS_PROVIDER)
                || manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) locate();
        else finish("unavailable", null);
    }

    void cancel() {
        handler.removeCallbacks(timeout);
        manager.removeUpdates(this);
        requestId = null;
    }

    private void finish(String status, Location point) {
        if (requestId == null) return;
        try {
            JSONObject data = new JSONObject().put("type", "rapid-location").put("id", requestId).put("status", status);
            if (point != null) data.put("latitude", point.getLatitude()).put("longitude", point.getLongitude());
            web.postWebMessage(new WebMessage(data.toString()), Uri.parse(AppConfig.ORIGIN));
        } catch (JSONException ignored) { }
        cancel();
    }

    @Override public void onLocationChanged(Location point) { finish("ready", point); }
    @Override public void onStatusChanged(String provider, int status, Bundle extras) {}
    @Override public void onProviderEnabled(String provider) {}
    @Override public void onProviderDisabled(String provider) {}
}
