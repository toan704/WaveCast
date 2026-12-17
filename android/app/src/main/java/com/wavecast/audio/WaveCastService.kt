package com.wavecast.audio

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.SocketTimeoutException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

class WaveCastService : Service() {

    enum class ConnState { STOPPED, SEARCHING, CONNECTED }

    data class Status(
        val state: ConnState = ConnState.STOPPED,
        val title: String = "Chưa bắt đầu",
        val detail: String = "Tự tìm máy tính cùng Wi-Fi (UDP độ trễ thấp)",
        val pcIp: String = "",
        val pcHost: String = ""
    )

    companion object {
        const val UDP_PORT = 55585
        const val DISCOVERY_PORT = 55586
        const val ACTION_START = "com.wavecast.audio.START"
        const val ACTION_STOP = "com.wavecast.audio.STOP"
        const val ACTION_REFRESH = "com.wavecast.audio.REFRESH"

        private const val CHANNEL_ID = "wavecast_audio_channel"
        private const val NOTIF_ID = 3001

        private val TAG_SPK = byteArrayOf('W'.code.toByte(), 'C'.code.toByte(), 'S'.code.toByte(), '1'.code.toByte())
        private val TAG_MIC = byteArrayOf('W'.code.toByte(), 'C'.code.toByte(), 'M'.code.toByte(), '1'.code.toByte())
        private val TAG_CTL = byteArrayOf('W'.code.toByte(), 'C'.code.toByte(), 'H'.code.toByte(), '1'.code.toByte())

        @Volatile
        var currentStatus: Status = Status()
            private set

        @Volatile
        var isRunning: Boolean = false
            private set

        private val listeners = CopyOnWriteArraySet<(Status) -> Unit>()

        fun addListener(l: (Status) -> Unit) {
            listeners.add(l)
            l(currentStatus)
        }

        fun removeListener(l: (Status) -> Unit) {
            listeners.remove(l)
        }

        private fun publish(st: Status) {
            currentStatus = st
            for (l in listeners) {
                try { l(st) } catch (_: Exception) {}
            }
        }
    }

    private lateinit var prefs: Prefs
    private val running = AtomicBoolean(false)
    private val micSeq = AtomicInteger(0)

    private var sock: DatagramSocket? = null
    private var beaconSock: DatagramSocket? = null
    private var audio: WaveCastAudio? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null
    private var multicastLock: WifiManager.MulticastLock? = null
    private var netCallback: ConnectivityManager.NetworkCallback? = null

    private var recvThread: Thread? = null
    private var beaconThread: Thread? = null
    private var heartbeatThread: Thread? = null

    @Volatile private var targetIp: String = ""
    @Volatile private var targetHost: String = ""
    @Volatile private var lastServerMs: Long = 0L
    @Volatile private var connected: Boolean = false
    @Volatile private var wantSpeaker: Boolean = true
    @Volatile private var wantMic: Boolean = true

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        createChannel()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                prefs.active = false
                stopBridge()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_REFRESH -> {
                if (running.get()) {
                    reloadConfigAndRestartAudio()
                }
                return START_STICKY
            }
            else -> {
                prefs.active = true
                startBridge()
                return START_STICKY
            }
        }
    }

    override fun onDestroy() {
        stopBridge()
        super.onDestroy()
    }

    private fun hasMicPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            this, Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    private fun startForegroundCompat(notif: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val micFlag = if (wantMic && hasMicPermission()) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            } else {
                0
            }
            try {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK or micFlag)
            } catch (_: SecurityException) {
                // On Android 14+ boot-completed background start, fallback to mediaPlayback until opened
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
            }
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        } else {
            startForeground(NOTIF_ID, notif)
        }
    }

    private fun startBridge() {
        wantSpeaker = prefs.wantSpeaker
        wantMic = prefs.wantMic && hasMicPermission()
        targetIp = prefs.manualIp.ifBlank { prefs.lastIp }
        targetHost = prefs.lastHost

        val initText = if (targetIp.isNotBlank()) "Đang kết nối tới $targetIp..." else "Đang tự tìm máy tính cùng Wi-Fi..."
        startForegroundCompat(buildNotification("Đang tìm máy tính...", initText))

        if (running.getAndSet(true)) {
            reloadConfigAndRestartAudio()
            return
        }
        isRunning = true
        connected = false
        lastServerMs = 0L

        acquireLocks()
        registerNetworkCallback()

        try {
            sock = DatagramSocket().apply {
                broadcast = true
                receiveBufferSize = 262144
                sendBufferSize = 262144
                soTimeout = 500
            }
        } catch (_: Exception) {
            stopBridge()
            stopSelf()
            return
        }

        audio = WaveCastAudio(this) { pcmBytes, len ->
            sendMicPacket(pcmBytes, len)
        }
        audio?.start(wantSpeaker, wantMic)

        updateStatus(
            ConnState.SEARCHING,
            if (targetHost.isNotBlank()) "Đang chờ $targetHost bật lại..." else "Đang tìm máy tính...",
            if (targetIp.isNotBlank()) "IP gần nhất: $targetIp (tự cập nhật nếu PC đổi IP)" else "Mở WaveCast trên PC cùng mạng Wi-Fi"
        )

        recvThread = Thread({ runUdpRecv() }, "WaveCast-UdpRecv").apply { start() }
        beaconThread = Thread({ runBeaconListener() }, "WaveCast-Beacon").apply { start() }
        heartbeatThread = Thread({ runHeartbeat() }, "WaveCast-Heartbeat").apply { start() }
    }

    private fun reloadConfigAndRestartAudio() {
        wantSpeaker = prefs.wantSpeaker
        wantMic = prefs.wantMic && hasMicPermission()
        val manual = prefs.manualIp
        if (manual.isNotBlank()) {
            targetIp = manual
        }
        startForegroundCompat(buildNotification(currentStatus.title, currentStatus.detail))
        audio?.start(wantSpeaker, wantMic)
        sendHelloNow()
    }

    private fun stopBridge() {
        if (!running.getAndSet(false)) {
            isRunning = false
            publish(Status())
            return
        }
        isRunning = false
        connected = false

        // Best-effort goodbye packet
        try {
            val ip = targetIp
            if (ip.isNotBlank()) {
                sendCtl(InetAddress.getByName(ip), UDP_PORT, JSONObject().put("cmd", "bye"))
            }
        } catch (_: Exception) {}

        audio?.stop()
        audio = null

        try { sock?.close() } catch (_: Exception) {}
        try { beaconSock?.close() } catch (_: Exception) {}
        sock = null
        beaconSock = null

        try { recvThread?.join(400) } catch (_: Exception) {}
        try { beaconThread?.join(400) } catch (_: Exception) {}
        try { heartbeatThread?.join(400) } catch (_: Exception) {}
        recvThread = null
        beaconThread = null
        heartbeatThread = null

        unregisterNetworkCallback()
        releaseLocks()
        publish(Status())
    }

    private fun sendMicPacket(pcmBytes: ByteArray, len: Int) {
        if (!running.get() || !connected || !wantMic) return
        val ip = targetIp
        val s = sock ?: return
        if (ip.isBlank()) return
        val pkt = ByteArray(8 + len)
        System.arraycopy(TAG_MIC, 0, pkt, 0, 4)
        val seq = micSeq.getAndIncrement()
        ByteBuffer.wrap(pkt, 4, 4).order(ByteOrder.LITTLE_ENDIAN).putInt(seq)
        System.arraycopy(pcmBytes, 0, pkt, 8, len)
        try {
            s.send(DatagramPacket(pkt, pkt.size, InetAddress.getByName(ip), UDP_PORT))
        } catch (_: Exception) {}
    }

    private fun sendCtl(addr: InetAddress, port: Int, json: JSONObject) {
        val s = sock ?: return
        val body = json.toString().toByteArray(Charsets.UTF_8)
        val pkt = ByteArray(8 + body.size)
        System.arraycopy(TAG_CTL, 0, pkt, 0, 4)
        System.arraycopy(body, 0, pkt, 8, body.size)
        try {
            s.send(DatagramPacket(pkt, pkt.size, addr, port))
        } catch (_: Exception) {}
    }

    private fun sendHelloNow() {
        val ip = targetIp
        if (ip.isBlank()) return
        val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".trim().take(36)
        val msg = JSONObject()
            .put("cmd", "hello")
            .put("device", deviceName)
            .put("mic", wantMic)
            .put("speaker", wantSpeaker)
            .put("rate", WaveCastAudio.SAMPLE_RATE)
        try {
            sendCtl(InetAddress.getByName(ip), UDP_PORT, msg)
        } catch (_: Exception) {}
    }

    private fun sendDiscoverBroadcast() {
        val msg = JSONObject().put("cmd", "discover")
        try {
            sendCtl(InetAddress.getByName("255.255.255.255"), UDP_PORT, msg)
        } catch (_: Exception) {}
    }

    private fun runHeartbeat() {
        var tick = 0
        while (running.get()) {
            if (targetIp.isNotBlank()) {
                sendHelloNow()
            }
            if (!connected && (tick % 2 == 0)) {
                sendDiscoverBroadcast()
            }
            val now = SystemClock.elapsedRealtime()
            if (connected && lastServerMs > 0L && (now - lastServerMs) > 3500L) {
                connected = false
                audio?.clearPlayback()
                val label = if (targetHost.isNotBlank()) "Đang chờ $targetHost bật lại..." else "Mất kết nối — đang chờ PC..."
                updateStatus(ConnState.SEARCHING, label, "Tự kết nối lại ngay khi PC mở nguồn")
            }
            tick++
            try { Thread.sleep(1000) } catch (_: InterruptedException) { break }
        }
    }

    private fun runUdpRecv() {
        val buf = ByteArray(4096)
        val pkt = DatagramPacket(buf, buf.size)
        while (running.get()) {
            val s = sock ?: break
            try {
                pkt.length = buf.size
                s.receive(pkt)
            } catch (_: SocketTimeoutException) {
                continue
            } catch (_: Exception) {
                break
            }
            val len = pkt.length
            if (len < 8) continue
            if (matches(buf, TAG_SPK)) {
                lastServerMs = SystemClock.elapsedRealtime()
                if (!connected) {
                    onServerOnline(pkt.address.hostAddress ?: targetIp, targetHost)
                }
                if (wantSpeaker) {
                    audio?.feedSpeakerPcm16(buf, 8, len - 8)
                }
            } else if (matches(buf, TAG_CTL)) {
                val text = String(buf, 8, len - 8, Charsets.UTF_8)
                try {
                    val obj = JSONObject(text)
                    val cmd = obj.optString("cmd")
                    val fromIp = pkt.address.hostAddress ?: ""
                    val host = obj.optString("host", targetHost)
                    if (cmd == "ack") {
                        lastServerMs = SystemClock.elapsedRealtime()
                        onServerOnline(fromIp, host)
                    } else if (cmd == "beacon" && obj.optString("app") == "WaveCast") {
                        handleDiscoveredPc(fromIp, host)
                    }
                } catch (_: Exception) {}
            }
        }
    }

    private fun runBeaconListener() {
        try {
            beaconSock = DatagramSocket(null).apply {
                reuseAddress = true
                broadcast = true
                bind(InetSocketAddress(DISCOVERY_PORT))
                soTimeout = 1000
            }
        } catch (_: Exception) {
            return
        }
        val buf = ByteArray(1024)
        val pkt = DatagramPacket(buf, buf.size)
        while (running.get()) {
            val bs = beaconSock ?: break
            try {
                pkt.length = buf.size
                bs.receive(pkt)
            } catch (_: SocketTimeoutException) {
                continue
            } catch (_: Exception) {
                break
            }
            val text = String(buf, 0, pkt.length, Charsets.UTF_8)
            try {
                val obj = JSONObject(text)
                if (obj.optString("app") == "WaveCast") {
                    val fromIp = pkt.address.hostAddress ?: obj.optString("ip", "")
                    val host = obj.optString("host", "")
                    handleDiscoveredPc(fromIp, host)
                }
            } catch (_: Exception) {}
        }
    }

    private fun handleDiscoveredPc(ip: String, host: String) {
        if (ip.isBlank()) return
        val manual = prefs.manualIp
        if (manual.isNotBlank() && manual != ip) return
        val ipChanged = ip != targetIp
        val hostChanged = host.isNotBlank() && host != targetHost
        if (ipChanged || !connected) {
            targetIp = ip
            prefs.lastIp = ip
            if (host.isNotBlank()) {
                targetHost = host
                prefs.lastHost = host
            }
            sendHelloNow()
        } else if (hostChanged) {
            targetHost = host
            prefs.lastHost = host
        }
    }

    private fun onServerOnline(ip: String, host: String) {
        val wasConnected = connected
        connected = true
        if (ip.isNotBlank()) {
            targetIp = ip
            prefs.lastIp = ip
        }
        if (host.isNotBlank()) {
            targetHost = host
            prefs.lastHost = host
        }
        if (!wasConnected) {
            val title = if (targetHost.isNotBlank()) "Đã kết nối: $targetHost" else "Đã kết nối PC"
            val parts = mutableListOf<String>()
            if (wantSpeaker) parts.add("Loa ngoài 100%")
            if (wantMic) parts.add("Micro 24/7")
            val detail = "${parts.joinToString(" + ")} • $targetIp"
            updateStatus(ConnState.CONNECTED, title, detail)
        }
    }

    private fun updateStatus(state: ConnState, title: String, detail: String) {
        val st = Status(state, title, detail, targetIp, targetHost)
        publish(st)
        try {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.notify(NOTIF_ID, buildNotification(title, detail))
        } catch (_: Exception) {}
    }

    private fun matches(buf: ByteArray, tag: ByteArray): Boolean {
        return buf[0] == tag[0] && buf[1] == tag[1] && buf[2] == tag[2] && buf[3] == tag[3]
    }

    private fun createChannel() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val ch = NotificationChannel(
            CHANNEL_ID,
            "WaveCast Audio",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Giữ kết nối Loa ngoài và Micro với PC khi tắt màn hình"
            setShowBadge(false)
        }
        nm.createNotificationChannel(ch)
    }

    private fun buildNotification(title: String, text: String): Notification {
        val openIntent = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val stopIntent = PendingIntent.getService(
            this, 1,
            Intent(this, WaveCastService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_wavecast)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(openIntent)
            .addAction(0, "Dừng", stopIntent)
            .build()
    }

    private fun acquireLocks() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "WaveCast::AudioLock").apply {
                acquire()
            }
        } catch (_: Exception) {}
        try {
            val wm = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                WifiManager.WIFI_MODE_FULL_LOW_LATENCY
            } else {
                @Suppress("DEPRECATION")
                WifiManager.WIFI_MODE_FULL_HIGH_PERF
            }
            wifiLock = wm.createWifiLock(mode, "WaveCast::WifiLock").apply { acquire() }
            multicastLock = wm.createMulticastLock("WaveCast::DiscoveryLock").apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (_: Exception) {}
    }

    private fun releaseLocks() {
        try { if (wakeLock?.isHeld == true) wakeLock?.release() } catch (_: Exception) {}
        try { if (wifiLock?.isHeld == true) wifiLock?.release() } catch (_: Exception) {}
        try { if (multicastLock?.isHeld == true) multicastLock?.release() } catch (_: Exception) {}
        wakeLock = null
        wifiLock = null
        multicastLock = null
    }

    private fun registerNetworkCallback() {
        try {
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            val cb = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    if (running.get()) {
                        Thread {
                            try { Thread.sleep(300) } catch (_: Exception) {}
                            sendDiscoverBroadcast()
                            sendHelloNow()
                        }.start()
                    }
                }
            }
            cm.registerDefaultNetworkCallback(cb)
            netCallback = cb
        } catch (_: Exception) {}
    }

    private fun unregisterNetworkCallback() {
        try {
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            netCallback?.let { cm.unregisterNetworkCallback(it) }
        } catch (_: Exception) {}
        netCallback = null
    }
}
