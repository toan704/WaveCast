package com.wavecast.audio

import android.content.Context

class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("wavecast_prefs", Context.MODE_PRIVATE)

    var manualIp: String
        get() = sp.getString("manual_ip", "") ?: ""
        set(v) { sp.edit().putString("manual_ip", v.trim()).apply() }

    var lastIp: String
        get() = sp.getString("last_ip", "") ?: ""
        set(v) { sp.edit().putString("last_ip", v.trim()).apply() }

    var lastHost: String
        get() = sp.getString("last_host", "") ?: ""
        set(v) { sp.edit().putString("last_host", v.trim()).apply() }

    var wantSpeaker: Boolean
        get() = sp.getBoolean("want_speaker", true)
        set(v) { sp.edit().putBoolean("want_speaker", v).apply() }

    var wantMic: Boolean
        get() = sp.getBoolean("want_mic", true)
        set(v) { sp.edit().putBoolean("want_mic", v).apply() }

    var autoReconnect: Boolean
        get() = sp.getBoolean("auto_reconnect", true)
        set(v) { sp.edit().putBoolean("auto_reconnect", v).apply() }

    var active: Boolean
        get() = sp.getBoolean("active", false)
        set(v) { sp.edit().putBoolean("active", v).apply() }
}
