package eg.selena.robot

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** سيلينا تصحى مع التابلت لوحدها، من غير ما حد يفتح حاجة. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            context.startForegroundService(Intent(context, SensorHubService::class.java))
            val face = Intent(context, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(face)
        }
    }
}
