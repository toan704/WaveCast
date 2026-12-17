package com.wavecast.audio

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.os.Process
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs
import kotlin.math.min

/**
 * Low-latency 48 kHz native Android audio engine:
 * - AudioTrack with USAGE_MEDIA + CONTENT_TYPE_MUSIC + PERFORMANCE_MODE_LOW_LATENCY + MODE_NORMAL
 *   => 100% full stereo loudspeaker volume (NEVER earpiece / call volume!).
 * - AudioRecord with AudioSource.MIC (NEVER VOICE_COMMUNICATION!)
 *   => 24/7 continuous raw microphone without switching speaker to earpiece!
 */
class WaveCastAudio(
    private val context: Context,
    private val onMicFrame: (ByteArray, Int) -> Unit
) {
    companion object {
        const val SAMPLE_RATE = 48000
        const val BLOCK_FRAMES = 240  // 5 ms @ 48 kHz
    }

    private val running = AtomicBoolean(false)
    private var playThread: Thread? = null
    private var recThread: Thread? = null

    // Stereo jitter ring buffer (interleaved L, R shorts)
    private val capFrames = SAMPLE_RATE / 2      // 500 ms max ring
    private val ring = ShortArray(capFrames * 2)
    private val ringLock = Object()
    private var rFrame = 0
    private var wFrame = 0
    private var availFrames = 0
    private var started = false
    private var lastL = 0f
    private var lastR = 0f

    private val startFillFrames = SAMPLE_RATE / 50   // 20 ms prime (960 frames)
    private val targetFillFrames = SAMPLE_RATE / 50  // 20 ms target
    private val maxFillFrames = (SAMPLE_RATE * 65) / 1000 // 65 ms max drift before trim

    fun start(enableSpeaker: Boolean, enableMic: Boolean) {
        stop()
        running.set(true)

        // Force MODE_NORMAL so Android ALWAYS routes USAGE_MEDIA to full stereo loudspeakers
        try {
            val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
            am.mode = AudioManager.MODE_NORMAL
        } catch (_: Exception) {}

        resetRing()

        if (enableSpeaker) {
            playThread = Thread({ runPlayer() }, "WaveCast-Player").apply { start() }
        }
        if (enableMic) {
            recThread = Thread({ runRecorder() }, "WaveCast-Mic").apply { start() }
        }
    }

    fun stop() {
        running.set(false)
        synchronized(ringLock) {
            ringLock.notifyAll()
        }
        try { playThread?.join(500) } catch (_: Exception) {}
        try { recThread?.join(500) } catch (_: Exception) {}
        playThread = null
        recThread = null
        resetRing()
    }

    fun clearPlayback() {
        synchronized(ringLock) {
            rFrame = 0
            wFrame = 0
            availFrames = 0
            started = false
        }
    }

    private fun resetRing() {
        synchronized(ringLock) {
            rFrame = 0
            wFrame = 0
            availFrames = 0
            started = false
            lastL = 0f
            lastR = 0f
        }
    }

    /** Push stereo PCM16 little-endian bytes received from PC (WCS1 payload). */
    fun feedSpeakerPcm16(buf: ByteArray, offset: Int, length: Int) {
        if (!running.get() || length < 4) return
        val frames = length / 4
        synchronized(ringLock) {
            var pos = offset
            for (i in 0 until frames) {
                val loL = buf[pos].toInt() and 0xFF
                val hiL = buf[pos + 1].toInt() shl 8
                val loR = buf[pos + 2].toInt() and 0xFF
                val hiR = buf[pos + 3].toInt() shl 8
                pos += 4
                val idx = wFrame * 2
                ring[idx] = (hiL or loL).toShort()
                ring[idx + 1] = (hiR or loR).toShort()
                wFrame++
                if (wFrame >= capFrames) wFrame = 0
            }
            availFrames += frames
            if (availFrames > maxFillFrames) {
                // Trim smoothly to targetFillFrames so latency never grows over hours
                val drop = availFrames - targetFillFrames
                rFrame = (rFrame + drop) % capFrames
                availFrames -= drop
            }
            ringLock.notify()
        }
    }

    private fun runPlayer() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        val minBuf = AudioTrack.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_OUT_STEREO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(BLOCK_FRAMES * 4 * 4)

        val track = try {
            AudioTrack.Builder()
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                        .build()
                )
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(SAMPLE_RATE)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                        .build()
                )
                .setBufferSizeInBytes(minBuf)
                .setTransferMode(AudioTrack.MODE_STREAM)
                .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
                .build()
        } catch (_: Exception) {
            return
        }

        val outBuf = ShortArray(BLOCK_FRAMES * 2)
        var fadeIn = 0
        try {
            track.play()
            while (running.get()) {
                var haveAudio = false
                synchronized(ringLock) {
                    if (!started) {
                        if (availFrames >= startFillFrames) {
                            started = true
                            fadeIn = 64
                        } else {
                            ringLock.wait(10)
                        }
                    }
                    if (started) {
                        if (availFrames >= BLOCK_FRAMES) {
                            haveAudio = true
                            for (i in 0 until BLOCK_FRAMES) {
                                val idx = rFrame * 2
                                var sL = ring[idx].toFloat()
                                var sR = ring[idx + 1].toFloat()
                                if (fadeIn > 0) {
                                    val g = (64 - fadeIn) / 64f
                                    sL *= g
                                    sR *= g
                                    fadeIn--
                                }
                                outBuf[i * 2] = sL.toInt().coerceIn(-32768, 32767).toShort()
                                outBuf[i * 2 + 1] = sR.toInt().coerceIn(-32768, 32767).toShort()
                                lastL = sL
                                lastR = sR
                                rFrame++
                                if (rFrame >= capFrames) rFrame = 0
                            }
                            availFrames -= BLOCK_FRAMES
                        } else {
                            started = false
                            // Drain remaining samples + smooth fade-out to zero (zero clicks)
                            var i = 0
                            while (i < BLOCK_FRAMES && availFrames > 0) {
                                val idx = rFrame * 2
                                lastL = ring[idx].toFloat()
                                lastR = ring[idx + 1].toFloat()
                                outBuf[i * 2] = ring[idx]
                                outBuf[i * 2 + 1] = ring[idx + 1]
                                rFrame++
                                if (rFrame >= capFrames) rFrame = 0
                                availFrames--
                                i++
                            }
                            while (i < BLOCK_FRAMES) {
                                lastL *= 0.92f
                                lastR *= 0.92f
                                if (abs(lastL) < 1f) lastL = 0f
                                if (abs(lastR) < 1f) lastR = 0f
                                outBuf[i * 2] = lastL.toInt().toShort()
                                outBuf[i * 2 + 1] = lastR.toInt().toShort()
                                i++
                            }
                            haveAudio = true
                        }
                    }
                }
                if (haveAudio) {
                    track.write(outBuf, 0, outBuf.size, AudioTrack.WRITE_BLOCKING)
                } else if (abs(lastL) > 0f || abs(lastR) > 0f) {
                    for (i in 0 until BLOCK_FRAMES) {
                        lastL *= 0.92f
                        lastR *= 0.92f
                        if (abs(lastL) < 1f) lastL = 0f
                        if (abs(lastR) < 1f) lastR = 0f
                        outBuf[i * 2] = lastL.toInt().toShort()
                        outBuf[i * 2 + 1] = lastR.toInt().toShort()
                    }
                    track.write(outBuf, 0, outBuf.size, AudioTrack.WRITE_BLOCKING)
                }
            }
        } catch (_: Exception) {
        } finally {
            try { track.stop() } catch (_: Exception) {}
            try { track.release() } catch (_: Exception) {}
        }
    }

    @SuppressLint("MissingPermission")
    private fun runRecorder() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        val minBuf = AudioRecord.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(BLOCK_FRAMES * 2 * 4)

        val recorder = try {
            // AudioSource.MIC (NOT VOICE_COMMUNICATION!) keeps Android in pure Media speaker mode
            AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                minBuf
            )
        } catch (_: Exception) {
            return
        }

        if (recorder.state != AudioRecord.STATE_INITIALIZED) {
            recorder.release()
            return
        }

        val pcmShorts = ShortArray(BLOCK_FRAMES)
        val outBytes = ByteArray(BLOCK_FRAMES * 2)
        val bb = ByteBuffer.wrap(outBytes).order(ByteOrder.LITTLE_ENDIAN)

        try {
            recorder.startRecording()
            while (running.get()) {
                var filled = 0
                while (filled < BLOCK_FRAMES && running.get()) {
                    val read = recorder.read(pcmShorts, filled, BLOCK_FRAMES - filled)
                    if (read > 0) {
                        filled += read
                    } else {
                        break
                    }
                }
                if (filled == BLOCK_FRAMES && running.get()) {
                    bb.clear()
                    val n = min(filled, BLOCK_FRAMES)
                    for (i in 0 until n) {
                        bb.putShort(pcmShorts[i])
                    }
                    onMicFrame(outBytes, n * 2)
                }
            }
        } catch (_: Exception) {
        } finally {
            try { recorder.stop() } catch (_: Exception) {}
            try { recorder.release() } catch (_: Exception) {}
        }
    }
}
