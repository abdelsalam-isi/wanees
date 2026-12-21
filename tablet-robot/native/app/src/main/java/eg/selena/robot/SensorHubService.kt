package eg.selena.robot

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.IBinder
import android.util.Log
import kotlin.math.sqrt

/**
 * خدمة الحساسات: تجرد كل حساس موجود فعلًا على الجهاز أول تشغيل،
 * وتبعت أحداث مفلترة (خبطة، ميلان خطر، نور طفى/ولع، حد قرب)
 * مش قراءات خام. الأحداث تروح للسيرفر عبر WebSocket (PROTOCOL.md).
 */
class SensorHubService : Service(), SensorEventListener {

    private lateinit var sensorManager: SensorManager
    private var lastImpactAt = 0L
    private var lastLightState: Boolean? = null // true = نور، false = ضلمة

    override fun onCreate() {
        super.onCreate()
        sensorManager = getSystemService(Context.SENSOR_SERVICE) as SensorManager
        startForeground(NOTIF_ID, buildNotification())
        inventorySensors()
        registerSensors()
    }

    /** الجرد الفعلي: ما نبنيش ميزة على حساس قبل ما نشوفه هنا بالاسم. */
    private fun inventorySensors() {
        val all = sensorManager.getSensorList(Sensor.TYPE_ALL)
        Log.i(TAG, "sensor inventory: ${all.size} sensors")
        all.forEach { s ->
            Log.i(TAG, "sensor type=${s.type} name=${s.name} vendor=${s.vendor} maxRange=${s.maximumRange}")
            emit("sensor", "${s.type}:${s.name}")
        }
    }

    private fun registerSensors() {
        val wanted = intArrayOf(
            Sensor.TYPE_ACCELEROMETER,      // خبطة / وقعة / اهتزاز الجسم
            Sensor.TYPE_GYROSCOPE,          // دوران الجسم
            Sensor.TYPE_MAGNETIC_FIELD,     // بوصلة
            Sensor.TYPE_LIGHT,              // نور الأوضة
            Sensor.TYPE_PROXIMITY,          // حد قرب أوي (لو موجود)
            Sensor.TYPE_ROTATION_VECTOR,    // اتجاه كامل
            Sensor.TYPE_GRAVITY,
            Sensor.TYPE_LINEAR_ACCELERATION
        )
        wanted.forEach { type ->
            sensorManager.getDefaultSensor(type)?.let { sensor ->
                sensorManager.registerListener(this, sensor, SensorManager.SENSOR_DELAY_UI)
            } ?: Log.w(TAG, "sensor type=$type not present on this device")
        }
    }

    override fun onSensorChanged(event: SensorEvent) {
        when (event.sensor.type) {
            Sensor.TYPE_ACCELEROMETER -> {
                val (x, y, z) = event.values
                val magnitude = sqrt(x * x + y * y + z * z)
                val now = System.currentTimeMillis()
                if (magnitude > IMPACT_THRESHOLD && now - lastImpactAt > 1200) {
                    lastImpactAt = now
                    emit("impact", "%.1f m/s2".format(magnitude))
                }
            }
            Sensor.TYPE_LIGHT -> {
                val lux = event.values[0]
                val bright = lux > DARK_LUX
                if (lastLightState != null && lastLightState != bright) {
                    emit(if (bright) "bright" else "dark", "%.0f lux".format(lux))
                }
                lastLightState = bright
            }
            Sensor.TYPE_PROXIMITY -> {
                val near = event.values[0] < event.sensor.maximumRange
                emit("proximity", if (near) "near" else "far")
            }
            // الجيروسكوب والبوصلة والاتجاه: ملخص دوري للسيرفر، مش كل قراءة.
            else -> Unit
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit

    /** نقطة خروج الأحداث الوحيدة — تتوصل بالـWebSocket في مرحلة الربط. */
    private fun emit(event: String, detail: String) {
        Log.i(TAG, "event $event — $detail")
        // TODO(stage-2): send {"type":"event","device":"tab-a7","ev":event,"detail":detail}
    }

    private fun buildNotification(): Notification {
        val channelId = "selena-sensors"
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(channelId, "حساسات سيلينا", NotificationManager.IMPORTANCE_LOW)
        )
        return Notification.Builder(this, channelId)
            .setContentTitle("سيلينا صاحية")
            .setContentText("بتسمع وبتشوف وبتحس باللي حواليها")
            .setSmallIcon(android.R.drawable.presence_online)
            .build()
    }

    override fun onDestroy() {
        sensorManager.unregisterListener(this)
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        private const val TAG = "SelenaSensors"
        private const val NOTIF_ID = 1
        private const val IMPACT_THRESHOLD = 24f // m/s² — خبطة حقيقية مش اهتزاز عادي
        private const val DARK_LUX = 10f
    }
}
