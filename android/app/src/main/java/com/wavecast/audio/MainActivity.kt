package com.wavecast.audio

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.google.android.material.button.MaterialButton
import com.google.android.material.materialswitch.MaterialSwitch

class MainActivity : AppCompatActivity() {

    private lateinit var prefs: Prefs
    private lateinit var tvStatus: TextView
    private lateinit var tvDetail: TextView
    private lateinit var swSpeaker: MaterialSwitch
    private lateinit var swMic: MaterialSwitch
    private lateinit var swAutoReconnect: MaterialSwitch
    private lateinit var etIp: EditText
    private lateinit var btnToggle: MaterialButton
    private lateinit var btnBattery: MaterialButton

    private val permLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ ->
        startServiceNow()
    }

    private val statusListener: (WaveCastService.Status) -> Unit = { st ->
        runOnUiThread { renderStatus(st) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        prefs = Prefs(this)

        tvStatus = findViewById(R.id.tvStatus)
        tvDetail = findViewById(R.id.tvDetail)
        swSpeaker = findViewById(R.id.swSpeaker)
        swMic = findViewById(R.id.swMic)
        swAutoReconnect = findViewById(R.id.swAutoReconnect)
        etIp = findViewById(R.id.etIp)
        btnToggle = findViewById(R.id.btnToggle)
        btnBattery = findViewById(R.id.btnBattery)

        swSpeaker.isChecked = prefs.wantSpeaker
        swMic.isChecked = prefs.wantMic
        swAutoReconnect.isChecked = prefs.autoReconnect
        etIp.setText(prefs.manualIp)

        swSpeaker.setOnCheckedChangeListener { _, checked ->
            prefs.wantSpeaker = checked
            if (WaveCastService.isRunning) refreshRunningService()
        }
        swMic.setOnCheckedChangeListener { _, checked ->
            prefs.wantMic = checked
            if (checked && !hasMicPermission()) {
                requestPermissionsAndStart()
            } else if (WaveCastService.isRunning) {
                refreshRunningService()
            }
        }
        swAutoReconnect.setOnCheckedChangeListener { _, checked ->
            prefs.autoReconnect = checked
        }

        btnToggle.setOnClickListener {
            if (WaveCastService.isRunning) {
                val stop = Intent(this, WaveCastService::class.java).setAction(WaveCastService.ACTION_STOP)
                startService(stop)
            } else {
                prefs.manualIp = etIp.text.toString().trim()
                if (!swSpeaker.isChecked && !swMic.isChecked) {
                    Toast.makeText(this, "Hãy bật ít nhất Loa ngoài hoặc Micro", Toast.LENGTH_SHORT).show()
                    return@setOnClickListener
                }
                requestPermissionsAndStart()
            }
        }

        btnBattery.setOnClickListener { requestIgnoreBatteryOptimization() }

        // Tự động kết nối ngay khi mở app nếu trước đó đang chạy & bật tự kết nối lại
        if (prefs.autoReconnect && prefs.active && !WaveCastService.isRunning) {
            if (!prefs.wantMic || hasMicPermission()) {
                startServiceNow()
            }
        }
    }

    override fun onStart() {
        super.onStart()
        WaveCastService.addListener(statusListener)
        updateBatteryButton()
    }

    override fun onStop() {
        WaveCastService.removeListener(statusListener)
        prefs.manualIp = etIp.text.toString().trim()
        super.onStop()
    }

    private fun hasMicPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            this, Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    private fun requestPermissionsAndStart() {
        val needed = mutableListOf<String>()
        if (swMic.isChecked && !hasMicPermission()) {
            needed.add(Manifest.permission.RECORD_AUDIO)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (needed.isNotEmpty()) {
            permLauncher.launch(needed.toTypedArray())
        } else {
            startServiceNow()
        }
    }

    private fun startServiceNow() {
        val intent = Intent(this, WaveCastService::class.java).setAction(WaveCastService.ACTION_START)
        ContextCompat.startForegroundService(this, intent)
    }

    private fun refreshRunningService() {
        val intent = Intent(this, WaveCastService::class.java).setAction(WaveCastService.ACTION_REFRESH)
        startService(intent)
    }

    private fun renderStatus(st: WaveCastService.Status) {
        tvStatus.text = st.title
        tvDetail.text = st.detail
        val colorRes = when (st.state) {
            WaveCastService.ConnState.CONNECTED -> R.color.ok
            WaveCastService.ConnState.SEARCHING -> R.color.wait
            WaveCastService.ConnState.STOPPED -> R.color.ink
        }
        tvStatus.setTextColor(ContextCompat.getColor(this, colorRes))

        val running = st.state != WaveCastService.ConnState.STOPPED
        btnToggle.text = if (running) "Dừng" else "Bắt đầu"
        btnToggle.backgroundTintList = ContextCompat.getColorStateList(
            this, if (running) R.color.err else R.color.brand
        )
        if (st.pcIp.isNotBlank() && etIp.text.isNullOrBlank()) {
            etIp.hint = "Đã tìm thấy: ${st.pcIp}"
        }
    }

    private fun updateBatteryButton() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        val ignoring = pm.isIgnoringBatteryOptimizations(packageName)
        btnBattery.visibility = if (ignoring) View.GONE else View.VISIBLE
    }

    @SuppressLint("BatteryLife")
    private fun requestIgnoreBatteryOptimization() {
        try {
            val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                data = Uri.parse("package:$packageName")
            }
            startActivity(intent)
        } catch (_: Exception) {
            try {
                startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            } catch (_: Exception) {}
        }
    }
}
