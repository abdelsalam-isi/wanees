package eg.selena.robot

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.WindowManager
import android.widget.TextView

/**
 * وش سيلينا: حالات وتعبيرات وملء شاشة وWake Lock.
 * الوش نفسه يترسم هنا (Canvas/Compose) في مرحلة البناء؛
 * الهيكل ده بيثبت الأذونات والتشغيل والخدمة.
 */
class MainActivity : Activity() {

    private val permissions = arrayOf(
        Manifest.permission.CAMERA,
        Manifest.permission.RECORD_AUDIO,
        Manifest.permission.ACCESS_FINE_LOCATION,
        Manifest.permission.POST_NOTIFICATIONS
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(TextView(this).apply {
            text = "سيلينا"
            textSize = 48f
            gravity = android.view.Gravity.CENTER
        })
        requestPermissionsIfNeeded()
        startForegroundService(Intent(this, SensorHubService::class.java))
    }

    private fun requestPermissionsIfNeeded() {
        val missing = permissions.filter {
            checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), 1)
    }
}
