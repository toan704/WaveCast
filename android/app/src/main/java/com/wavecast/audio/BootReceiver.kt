package com.wavecast.audio

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.content.ContextCompat

/** Tự khởi chạy WaveCastService khi khởi động lại điện thoại Android nếu bật Tự kết nối lại. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action ?: return
        if (action == Intent.ACTION_BOOT_COMPLETED || action == "android.intent.action.QUICKBOOT_POWERON") {
            val prefs = Prefs(context)
            if (prefs.autoReconnect && prefs.active) {
                val svc = Intent(context, WaveCastService::class.java).setAction(WaveCastService.ACTION_START)
                try {
                    ContextCompat.startForegroundService(context, svc)
                } catch (_: Exception) {}
            }
        }
    }
}
