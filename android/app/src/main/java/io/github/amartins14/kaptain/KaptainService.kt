package io.github.amartins14.kaptain

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Base64
import android.util.Log
import android.util.Range
import android.util.Size
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CaptureRequest
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.Camera2Interop
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors

/**
 * Foreground service: keeps the control connection alive with the screen off and runs
 * the front camera for motion detection, snapshots, the debug preview and the security
 * camera stream. The camera only runs while one of those needs it.
 */
class KaptainService : LifecycleService(), Core.Camera {

    private val main = Handler(Looper.getMainLooper())
    private val analysisExecutor = Executors.newSingleThreadExecutor()
    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    private var wakeLock: PowerManager.WakeLock? = null

    private var config = TabletConfig()
    private val voice by lazy { VoiceController(this, core) }
    @Volatile private var previewUntil = 0L
    @Volatile private var previewOverride = false
    @Volatile private var cameraState = "off"
    @Volatile private var lastFrameAt = 0L
    @Volatile private var lastMotionFrameAt = 0L
    @Volatile private var sentFps = 0.0
    @Volatile private var peakScore = 0.0
    @Volatile private var inputFps = 0.0
    private var inputCount = 0
    private var inputWindowStart = 0L
    @Volatile private var analyzedFrames = 0L
    private var detector: MotionDetector? = null
    private val snapshots = mutableListOf<(String?, String?) -> Unit>()
    private val previewExpiry = Runnable { reevaluate() }
    /** What the camera can do (sizes, frame rates), for the panel's choices. Null until read. */
    @Volatile private var capabilities: JSONObject? = null
    /** Size of the last streamed frame, as "WxH". */
    @Volatile private var streamSize: String? = null

    override fun onCreate() {
        super.onCreate()
        goForeground(camera = false)
        core.camera = this
        core.voice = voice
        core.start()
        readCapabilities()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        core.start()
        return START_STICKY
    }

    override fun onDestroy() {
        if (core.camera === this) core.camera = null
        if (core.voice === voice) core.voice = null
        unbind()
        analysisExecutor.shutdown()
        super.onDestroy()
    }

    // ---- Core.Camera ------------------------------------------------------------------

    override fun update(config: TabletConfig) {
        main.post {
            val motionChanged = config.motionSensitivity != this.config.motionSensitivity ||
                config.motionCooldownSeconds != this.config.motionCooldownSeconds || !config.motionEnabled
            // A new size or frame rate needs the camera set up again; quality applies per frame.
            val rebind = config.cameraResolution != this.config.cameraResolution || config.cameraMaxFps != this.config.cameraMaxFps ||
                config.cameraOrientation != this.config.cameraOrientation
            this.config = config
            if (motionChanged || rebind) detector = null
            if (rebind && analysis != null) unbind()
            reevaluate()
        }
    }

    override fun preview(seconds: Int, override: Boolean) {
        main.post {
            previewUntil = if (seconds > 0) SystemClock.elapsedRealtime() + seconds * 1000L else 0L
            previewOverride = override && seconds > 0
            main.removeCallbacks(previewExpiry)
            if (seconds > 0) main.postDelayed(previewExpiry, seconds * 1000L + 200)
            reevaluate()
        }
    }

    override fun snapshot(done: (String?, String?) -> Unit) {
        main.post {
            if (!hasPermission()) {
                done(null, "permission_required")
                return@post
            }
            synchronized(snapshots) { snapshots.add(done) }
            reevaluate()
            main.postDelayed({
                val late = synchronized(snapshots) { snapshots.remove(done) }
                if (late) {
                    done(null, "timeout")
                    reevaluate()
                }
            }, 8000)
        }
    }

    override fun cameraState(into: JSONObject) {
        val fps = if (streamWanted() && SystemClock.elapsedRealtime() - lastFrameAt < 3000) sentFps else 0.0
        into.put("camera", JSONObject().put("state", cameraState).put("streaming", streamWanted()).put("fps", fps)
            .put("input_fps", if (cameraState == "running") inputFps else 0.0)
            .put("stream_size", streamSize ?: JSONObject.NULL)
            .put("capabilities", capabilities ?: JSONObject.NULL))
        if (config.motionEnabled) {
            val d = detector
            // Peak changed-cell share since the last report, against the threshold: for tuning.
            val peak = peakScore
            peakScore = 0.0
            into.put("motion", JSONObject()
                .put("active", d?.active == true)
                .put("camera", cameraState)
                .put("score", Math.round(peak * 1000) / 10.0)
                .put("threshold", d?.let { Math.round(it.threshold * 1000) / 10.0 } ?: JSONObject.NULL)
                .put("frames", analyzedFrames)
                .put("light", d?.lastLight ?: JSONObject.NULL))
        }
    }

    // ---- Camera lifecycle (main thread) ------------------------------------------------

    private fun streamWanted(): Boolean {
        val previewing = previewUntil > SystemClock.elapsedRealtime()
        return (config.cameraEnabled && (config.securityCamera || previewing)) || (previewOverride && previewing)
    }

    private fun reevaluate() {
        val pending = synchronized(snapshots) { snapshots.isNotEmpty() }
        val wanted = config.motionEnabled || streamWanted() || pending
        when {
            !wanted -> unbind()
            !hasPermission() -> {
                unbind()
                setState("permission_required")
            }
            analysis == null -> bind()
        }
    }

    private fun hasPermission() =
        ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun bind() {
        setState("starting")
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val cameraProvider = future.get()
                val selector = lens(cameraProvider)
                if (selector == null) {
                    setState("unavailable")
                    return@addListener
                }
                val builder = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_YUV_420_888)
                val wanted = config.cameraResolution
                if (wanted == null) {
                    @Suppress("DEPRECATION")
                    builder.setTargetResolution(Size(640, 480))
                } else {
                    // A chosen size is one the camera reported, in its own (landscape) frame:
                    // ask for exactly that one, falling back to the closest CameraX accepts.
                    // CameraX may still cap analysis below the camera's largest size (on the
                    // SM-T580 front camera at 1280x720); the report's stream_size says what
                    // is really sent.
                    val size = Size(wanted.first, wanted.second)
                    builder.setResolutionSelector(ResolutionSelector.Builder()
                        .setResolutionStrategy(ResolutionStrategy(size, ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER))
                        .setResolutionFilter { sizes, _ -> sizes.sortedBy { if (it == size) 0 else 1 } }
                        .setAllowedResolutionMode(ResolutionSelector.PREFER_HIGHER_RESOLUTION_OVER_CAPTURE_RATE)
                        .build())
                }
                slowestFps(cameraProvider, selector, config.cameraMaxFps)?.let { range ->
                    Camera2Interop.Extender(builder).setCaptureRequestOption(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, range)
                }
                // A fixed orientation measures the picture against a fixed screen rotation, so
                // frames keep one shape whatever the screen does. Otherwise they follow the
                // screen's rotation when the camera starts.
                fixedRotation(config.cameraOrientation)?.let { builder.setTargetRotation(it) }
                val useCase = builder.build()
                useCase.setAnalyzer(analysisExecutor, ::analyze)
                cameraProvider.unbindAll()
                cameraProvider.bindToLifecycle(this, selector, useCase)
                provider = cameraProvider
                analysis = useCase
                goForeground(camera = true)
                acquireWake()
                setState("running")
            } catch (e: Exception) {
                Log.w(TAG, "camera bind failed: ${e.javaClass.simpleName}")
                setState("unavailable")
            }
        }, ContextCompat.getMainExecutor(this))
    }

    /**
     * The supported frame rate range with the lowest minimum. Auto-exposure may then
     * slow down in a dark room and expose each frame longer (on the SM-T580's front
     * camera 125 ms at 8 fps instead of 60 ms at 15 fps), so the picture is not black.
     * In normal light it still runs at full speed. Null keeps the camera's default.
     */
    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun slowestFps(cameraProvider: ProcessCameraProvider, selector: CameraSelector, maxFps: Int): Range<Int>? = try {
        val ranges = fpsRanges(cameraProvider, selector)
        (Frames.slowestRange(ranges, minOf(maxFps, 15)) ?: Frames.slowestRange(ranges))?.let { Range(it.first, it.second) }
    } catch (e: Exception) {
        null
    }

    /** The screen rotation (Surface.ROTATION_*) that is landscape or portrait on this device, or null to follow the screen. */
    private fun fixedRotation(orientation: String): Int? {
        if (orientation != "landscape" && orientation != "portrait") return null
        val display = getSystemService(android.hardware.display.DisplayManager::class.java)
            ?.getDisplay(android.view.Display.DEFAULT_DISPLAY) ?: return null
        val metrics = android.util.DisplayMetrics()
        @Suppress("DEPRECATION")
        display.getRealMetrics(metrics)
        return Frames.fixedRotation(orientation == "landscape", display.rotation, metrics.widthPixels, metrics.heightPixels)
    }

    private fun lens(cameraProvider: ProcessCameraProvider): CameraSelector? = when {
        cameraProvider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA) -> CameraSelector.DEFAULT_FRONT_CAMERA
        cameraProvider.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA) -> CameraSelector.DEFAULT_BACK_CAMERA
        else -> null
    }

    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun characteristics(cameraProvider: ProcessCameraProvider, selector: CameraSelector) =
        selector.filter(cameraProvider.availableCameraInfos).firstOrNull()?.let { Camera2CameraInfo.from(it) }

    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun fpsRanges(cameraProvider: ProcessCameraProvider, selector: CameraSelector): List<Pair<Int, Int>> =
        characteristics(cameraProvider, selector)?.getCameraCharacteristic(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)
            ?.map { it.lower to it.upper } ?: emptyList()

    /**
     * Reads the lens's frame sizes and frame rates once (without opening the camera), so
     * the panel can offer only what this tablet supports.
     */
    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun readCapabilities() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val cameraProvider = future.get()
                val selector = lens(cameraProvider) ?: return@addListener
                val map = characteristics(cameraProvider, selector)
                    ?.getCameraCharacteristic(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                val sizes = map?.getOutputSizes(ImageFormat.YUV_420_888)?.map { it.width to it.height } ?: emptyList()
                val caps = Frames.capabilities(sizes, fpsRanges(cameraProvider, selector))
                capabilities = JSONObject()
                    .put("sizes", org.json.JSONArray(caps.first.map { "${it.first}x${it.second}" }))
                    .put("max_fps", caps.second)
                core.reportSoon()
            } catch (e: Exception) {
                Log.w(TAG, "camera capabilities failed: ${e.javaClass.simpleName}")
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun unbind() {
        analysis?.clearAnalyzer()
        provider?.unbindAll()
        analysis = null
        detector?.let { if (it.active) core.onMotion(false) }
        detector = null
        releaseWake()
        if (cameraState == "running" || cameraState == "starting") {
            goForeground(camera = false)
            setState("off")
        }
    }

    private fun setState(state: String) {
        if (cameraState != state) {
            cameraState = state
            core.reportSoon()
        }
    }

    // ---- Frames (analysis thread) -----------------------------------------------------

    // Reused per-frame buffers (analysis thread only).
    private var yBuf = ByteArray(0)
    private var uBuf = ByteArray(0)
    private var vBuf = ByteArray(0)
    private val inFlight = java.util.concurrent.atomic.AtomicInteger(0)
    private val sentTimes = ArrayDeque<Long>()

    private fun copy(buffer: java.nio.ByteBuffer, into: ByteArray): ByteArray {
        val size = buffer.remaining()
        val target = if (into.size >= size) into else ByteArray(size)
        buffer.get(target, 0, size)
        buffer.rewind()
        return target
    }

    private fun analyze(image: ImageProxy) {
        try {
            val now = SystemClock.elapsedRealtime()
            inputCount++
            if (now - inputWindowStart >= 2000) {
                inputFps = Math.round(inputCount * 1000.0 / (now - inputWindowStart) * 10) / 10.0
                inputCount = 0
                inputWindowStart = now
            }
            val cfg = config
            val yPlane = image.planes[0]
            yBuf = copy(yPlane.buffer, yBuf)

            if (cfg.motionEnabled && now - lastMotionFrameAt >= MOTION_INTERVAL_MS) {
                lastMotionFrameAt = now
                val d = detector ?: MotionDetector(cfg.motionSensitivity, cfg.motionCooldownSeconds * 1000L).also { detector = it }
                val changed = d.feed(yBuf, image.width, image.height, yPlane.rowStride, now)
                analyzedFrames++
                if (d.lastScore > peakScore) peakScore = d.lastScore
                if (changed) core.onMotion(d.active)
            }

            val waiting = synchronized(snapshots) { snapshots.toList().also { snapshots.clear() } }
            // Preview and security stream at the camera's own rate. 20% tolerance: a camera at
            // 16 fps (62 ms) must not miss a 15 fps (66 ms) slot.
            val streamDue = streamWanted() && inFlight.get() < MAX_IN_FLIGHT && now - lastFrameAt >= 800L / cfg.cameraMaxFps
            if (waiting.isEmpty() && !streamDue) return

            uBuf = copy(image.planes[1].buffer, uBuf)
            vBuf = copy(image.planes[2].buffer, vBuf)
            val rotation = (image.imageInfo.rotationDegrees + cfg.cameraRotation) % 360
            val uv = image.planes[1]
            if (waiting.isNotEmpty()) {
                val full = encode(image, rotation, maxOf(SNAPSHOT_MAX_SIDE, streamSide(cfg)), yPlane.rowStride, uv.rowStride, uv.pixelStride, cfg.cameraQuality)
                waiting.forEach { it(full, null) }
                main.post { reevaluate() }
            }
            if (streamDue) {
                lastFrameAt = now
                val frame = encode(image, rotation, streamSide(cfg), yPlane.rowStride, uv.rowStride, uv.pixelStride, cfg.cameraQuality, stream = true)
                inFlight.incrementAndGet()
                core.sendFrame(frame) { ok ->
                    inFlight.decrementAndGet()
                    if (ok) recordSent()
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "frame failed: ${e.javaClass.simpleName}")
        } finally {
            image.close()
        }
    }

    /** Longest side of streamed frames: the chosen size's, or the default. */
    private fun streamSide(cfg: TabletConfig) = cfg.cameraResolution?.let { maxOf(it.first, it.second) } ?: STREAM_MAX_SIDE

    private fun encode(image: ImageProxy, rotation: Int, maxSide: Int, yRowStride: Int, uvRowStride: Int, uvPixelStride: Int,
                       quality: Int, stream: Boolean = false): String {
        val factor = Frames.factorFor(image.width, image.height, maxSide)
        val nv21 = Frames.convert(yBuf, yRowStride, uBuf, vBuf, uvRowStride, uvPixelStride, image.width, image.height, factor, rotation)
        val out = ByteArrayOutputStream(nv21.width * nv21.height / 4)
        YuvImage(nv21.data, ImageFormat.NV21, nv21.width, nv21.height, null)
            .compressToJpeg(Rect(0, 0, nv21.width, nv21.height), quality, out)
        if (stream) streamSize = "${nv21.width}x${nv21.height}"
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    /** Frames HA accepted in the last two seconds, as a rate. */
    @Synchronized
    private fun recordSent() {
        val now = SystemClock.elapsedRealtime()
        sentTimes.addLast(now)
        while (sentTimes.isNotEmpty() && now - sentTimes.first() > 2000) sentTimes.removeFirst()
        sentFps = Math.round(sentTimes.size / 2.0 * 10) / 10.0
    }

    // ---- Foreground and power ---------------------------------------------------------

    private fun goForeground(camera: Boolean) {
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && manager.getNotificationChannel(CHANNEL) == null) {
            manager.createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.service_channel), NotificationManager.IMPORTANCE_MIN))
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val notification: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(if (camera) R.string.service_text_camera else R.string.service_text))
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .setContentIntent(open)
            .build()
        var type = 0
        if (Build.VERSION.SDK_INT >= 34) type = ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
        if (camera && Build.VERSION.SDK_INT >= 30) type = type or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, type)
    }

    private fun acquireWake() {
        if (wakeLock?.isHeld == true) return
        val power = getSystemService(PowerManager::class.java)
        wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Kaptain:camera").apply {
            setReferenceCounted(false)
            acquire()
        }
    }

    private fun releaseWake() {
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
    }

    companion object {
        private const val TAG = "KaptainCamera"
        private const val CHANNEL = "kaptain"
        private const val NOTIFICATION_ID = 1
        private const val MOTION_INTERVAL_MS = 333L
        private const val MAX_IN_FLIGHT = 4
        private const val STREAM_MAX_SIDE = 640
        private const val SNAPSHOT_MAX_SIDE = 1280

        fun start(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, KaptainService::class.java))
        }

    }
}
