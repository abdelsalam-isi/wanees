package io.github.nanomuse.capabilities

import android.Manifest
import android.app.AlarmManager
import android.app.AppOpsManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.media.ImageReader
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.PowerManager
import android.os.StatFs
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.provider.CallLog
import android.provider.ContactsContract
import android.provider.MediaStore
import android.provider.Telephony
import android.telephony.SmsManager
import android.util.Base64
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.openminis.app.R
import com.openminis.app.accessibility.MinisAccessibilityService
import com.openminis.app.offload.MinisNotificationListenerService
import com.openminis.app.speech.TextToSpeechManager
import io.github.nanomuse.deeplink.OwnScheme
import io.github.nanomuse.deeplink.WaneesScreens
import io.github.nanomuse.hands.HandsApps
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.Instant
import java.time.OffsetDateTime
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject

/**
 * Wanees: the phone-side handlers behind the brain's device tools. Each
 * handler takes the tool's args and returns its data object, or throws
 * [WaneesToolException] with a plain Arabic reason the brain can relay.
 * Gating and permission checks live in [WaneesCapabilities.dispatch]; these
 * functions assume they may run and still fail honestly when Android says no.
 */
object WaneesDeviceTools {

    class WaneesToolException(val errorAr: String) : Exception(errorAr)

    private fun fail(ar: String): Nothing = throw WaneesToolException(ar)

    private fun limit(args: JSONObject, def: Int, max: Int): Int =
        args.optInt("limit", def).coerceIn(1, max)

    // ── contacts ─────────────────────────────────────────────────────────

    fun contactsList(context: Context, args: JSONObject): JSONObject =
        contactsQuery(context, null, limit(args, 50, 200))

    fun contactsSearch(context: Context, args: JSONObject): JSONObject {
        val q = args.optString("query").trim()
        if (q.isEmpty()) fail("محتاج كلمة للبحث في جهات الاتصال")
        return contactsQuery(context, q, limit(args, 20, 100))
    }

    private fun contactsQuery(context: Context, query: String?, max: Int): JSONObject {
        val uri = ContactsContract.CommonDataKinds.Phone.CONTENT_URI
        val proj = arrayOf(
            ContactsContract.CommonDataKinds.Phone.CONTACT_ID,
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
        )
        val sel = if (query == null) null else
            "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ? OR ${ContactsContract.CommonDataKinds.Phone.NUMBER} LIKE ?"
        val selArgs = if (query == null) null else arrayOf("%$query%", "%$query%")
        val out = JSONArray()
        context.contentResolver.query(uri, proj, sel, selArgs, ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " ASC")
            ?.use { c ->
                while (c.moveToNext() && out.length() < max) {
                    out.put(
                        JSONObject()
                            .put("id", c.getLong(0))
                            .put("name", c.getString(1) ?: "")
                            .put("phone", c.getString(2) ?: ""),
                    )
                }
            } ?: fail("مش قادر أوصل لجهات الاتصال دلوقتي")
        return JSONObject().put("contacts", out)
    }

    fun contactsCreate(context: Context, args: JSONObject): JSONObject {
        val name = args.optString("name").trim()
        val phone = args.optString("phone").trim()
        if (name.isEmpty() || phone.isEmpty()) fail("محتاج الاسم ورقم التليفون")
        val email = args.optString("email").trim()
        val ops = arrayListOf<android.content.ContentProviderOperation>()
        ops += android.content.ContentProviderOperation.newInsert(ContactsContract.RawContacts.CONTENT_URI)
            .withValue(ContactsContract.RawContacts.ACCOUNT_TYPE, null)
            .withValue(ContactsContract.RawContacts.ACCOUNT_NAME, null)
            .build()
        ops += android.content.ContentProviderOperation.newInsert(ContactsContract.Data.CONTENT_URI)
            .withValueBackReference(ContactsContract.Data.RAW_CONTACT_ID, 0)
            .withValue(ContactsContract.Data.MIMETYPE, ContactsContract.CommonDataKinds.StructuredName.CONTENT_ITEM_TYPE)
            .withValue(ContactsContract.CommonDataKinds.StructuredName.DISPLAY_NAME, name)
            .build()
        ops += android.content.ContentProviderOperation.newInsert(ContactsContract.Data.CONTENT_URI)
            .withValueBackReference(ContactsContract.Data.RAW_CONTACT_ID, 0)
            .withValue(ContactsContract.Data.MIMETYPE, ContactsContract.CommonDataKinds.Phone.CONTENT_ITEM_TYPE)
            .withValue(ContactsContract.CommonDataKinds.Phone.NUMBER, phone)
            .withValue(ContactsContract.CommonDataKinds.Phone.TYPE, ContactsContract.CommonDataKinds.Phone.TYPE_MOBILE)
            .build()
        if (email.isNotEmpty()) {
            ops += android.content.ContentProviderOperation.newInsert(ContactsContract.Data.CONTENT_URI)
                .withValueBackReference(ContactsContract.Data.RAW_CONTACT_ID, 0)
                .withValue(ContactsContract.Data.MIMETYPE, ContactsContract.CommonDataKinds.Email.CONTENT_ITEM_TYPE)
                .withValue(ContactsContract.CommonDataKinds.Email.ADDRESS, email)
                .withValue(ContactsContract.CommonDataKinds.Email.TYPE, ContactsContract.CommonDataKinds.Email.TYPE_HOME)
                .build()
        }
        val results = context.contentResolver.applyBatch(ContactsContract.AUTHORITY, ops)
        val id = results.firstOrNull()?.uri?.lastPathSegment?.toLongOrNull() ?: 0L
        return JSONObject().put("created", true).put("id", id).put("name", name).put("phone", phone)
    }

    // ── calendar ─────────────────────────────────────────────────────────

    fun calendarList(context: Context, args: JSONObject): JSONObject {
        val days = args.optInt("days_ahead", 7).coerceIn(1, 31)
        val begin = System.currentTimeMillis()
        val end = begin + days * 24L * 60 * 60 * 1000
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon()
            .appendPath(begin.toString()).appendPath(end.toString()).build()
        val proj = arrayOf(
            CalendarContract.Instances.EVENT_ID,
            CalendarContract.Instances.TITLE,
            CalendarContract.Instances.BEGIN,
            CalendarContract.Instances.END,
            CalendarContract.Instances.EVENT_LOCATION,
            CalendarContract.Instances.ALL_DAY,
        )
        val out = JSONArray()
        context.contentResolver.query(uri, proj, null, null, CalendarContract.Instances.BEGIN + " ASC")
            ?.use { c ->
                while (c.moveToNext() && out.length() < 100) {
                    out.put(
                        JSONObject()
                            .put("id", c.getLong(0))
                            .put("title", c.getString(1) ?: "")
                            .put("start", Instant.ofEpochMilli(c.getLong(2)).toString())
                            .put("end", Instant.ofEpochMilli(c.getLong(3)).toString())
                            .put("location", c.getString(4) ?: "")
                            .put("all_day", c.getInt(5) == 1),
                    )
                }
            } ?: fail("مش قادر أوصل للتقويم دلوقتي")
        return JSONObject().put("events", out)
    }

    fun calendarCreate(context: Context, args: JSONObject): JSONObject {
        val title = args.optString("title").trim()
        if (title.isEmpty()) fail("محتاج عنوان للحدث")
        val startMs = parseTime(args.optString("start")) ?: fail("محتاج وقت بداية واضح للحدث")
        val endMs = parseTime(args.optString("end")) ?: (startMs + 60 * 60 * 1000L)
        if (endMs <= startMs) fail("وقت النهاية لازم يكون بعد وقت البداية")
        val calId = writableCalendarId(context) ?: fail("مفيش تقويم قابل للكتابة على الموبايل")
        val values = ContentValues().apply {
            put(CalendarContract.Events.CALENDAR_ID, calId)
            put(CalendarContract.Events.TITLE, title)
            put(CalendarContract.Events.DTSTART, startMs)
            put(CalendarContract.Events.DTEND, endMs)
            put(CalendarContract.Events.EVENT_TIMEZONE, java.util.TimeZone.getDefault().id)
            args.optString("description").trim().takeIf { it.isNotEmpty() }?.let { put(CalendarContract.Events.DESCRIPTION, it) }
            args.optString("location").trim().takeIf { it.isNotEmpty() }?.let { put(CalendarContract.Events.EVENT_LOCATION, it) }
        }
        val uri = context.contentResolver.insert(CalendarContract.Events.CONTENT_URI, values)
            ?: fail("مش قادر أضيف الحدث دلوقتي")
        return JSONObject().put("created", true).put("id", uri.lastPathSegment?.toLongOrNull() ?: 0L).put("title", title)
    }

    private fun writableCalendarId(context: Context): Long? {
        val proj = arrayOf(CalendarContract.Calendars._ID, CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL)
        context.contentResolver.query(CalendarContract.Calendars.CONTENT_URI, proj, null, null, null)?.use { c ->
            while (c.moveToNext()) {
                if (c.getInt(1) >= CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR) return c.getLong(0)
            }
        }
        return null
    }

    /** ISO-8601 with offset, or epoch milliseconds as a number. */
    private fun parseTime(raw: String): Long? {
        val s = raw.trim()
        if (s.isEmpty()) return null
        s.toLongOrNull()?.let { return it }
        return runCatching { OffsetDateTime.parse(s).toInstant().toEpochMilli() }.getOrNull()
            ?: runCatching { Instant.parse(s).toEpochMilli() }.getOrNull()
    }

    // ── alarms ───────────────────────────────────────────────────────────

    fun alarmsSet(context: Context, args: JSONObject): JSONObject {
        val hour = args.optInt("hour", -1)
        val minute = args.optInt("minute", -1)
        if (hour !in 0..23 || minute !in 0..59) fail("محتاج ساعة ودقيقة صح للمنبه")
        val label = args.optString("label").trim()
        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            putExtra(AlarmClock.EXTRA_HOUR, hour)
            putExtra(AlarmClock.EXTRA_MINUTES, minute)
            if (label.isNotEmpty()) putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, true)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        try {
            context.startActivity(intent)
        } catch (e: Exception) {
            fail("مفيش تطبيق ساعة على الموبايل يقدر يظبط المنبه")
        }
        return JSONObject().put("set", true).put("hour", hour).put("minute", minute).put("label", label)
    }

    fun alarmsNext(context: Context, args: JSONObject): JSONObject {
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val next = am.nextAlarmClock ?: return JSONObject().put("none", true)
        return JSONObject().put("none", false).put("trigger_ms", next.triggerTime)
            .put("trigger", Instant.ofEpochMilli(next.triggerTime).toString())
    }

    // ── location ─────────────────────────────────────────────────────────

    fun locationGet(context: Context, args: JSONObject): JSONObject {
        val lm = context.getSystemService(Context.LOCATION_SERVICE) as android.location.LocationManager
        val fine = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        val providers = buildList {
            if (fine) add(android.location.LocationManager.GPS_PROVIDER)
            add(android.location.LocationManager.NETWORK_PROVIDER)
        }.filter { runCatching { lm.isProviderEnabled(it) }.getOrDefault(false) }
        if (providers.isEmpty()) fail("خدمة الموقع مقفولة على الموبايل")
        var best: android.location.Location? = null
        for (p in providers) {
            runCatching { lm.getLastKnownLocation(p) }.getOrNull()?.let { loc ->
                if (best == null || loc.time > best!!.time) best = loc
            }
        }
        val stale = best == null || System.currentTimeMillis() - best!!.time > 2 * 60 * 1000
        if (stale) {
            val fresh = oneShotLocation(lm, providers.first())
            if (fresh != null) best = fresh
        }
        val loc = best ?: fail("مش قادر أحدد الموقع دلوقتي، جرب تاني")
        return JSONObject()
            .put("lat", loc.latitude).put("lng", loc.longitude)
            .put("accuracy_m", if (loc.hasAccuracy()) loc.accuracy.toDouble() else JSONObject.NULL)
            .put("provider", loc.provider ?: "").put("time_ms", loc.time)
    }

    private fun oneShotLocation(lm: android.location.LocationManager, provider: String): android.location.Location? {
        val latch = CountDownLatch(1)
        var result: android.location.Location? = null
        val listener = object : android.location.LocationListener {
            override fun onLocationChanged(location: android.location.Location) {
                result = location
                latch.countDown()
            }
            @Deprecated("deprecated in API 29")
            override fun onStatusChanged(provider: String?, status: Int, extras: android.os.Bundle?) {}
            override fun onProviderEnabled(provider: String) {}
            override fun onProviderDisabled(provider: String) { latch.countDown() }
        }
        return try {
            lm.requestSingleUpdate(provider, listener, android.os.Looper.getMainLooper())
            latch.await(8, TimeUnit.SECONDS)
            result
        } catch (e: Exception) {
            null
        } finally {
            runCatching { lm.removeUpdates(listener) }
        }
    }

    // ── notifications ────────────────────────────────────────────────────

    fun notificationsList(context: Context, args: JSONObject): JSONObject {
        if (!MinisNotificationListenerService.isEnabled(context)) {
            fail("خدمة قراءة الإشعارات مش مفعّلة، فعّلها من الإعدادات")
        }
        val active = MinisNotificationListenerService.getActiveNotifications()
            ?: fail("مش قادر أوصل للإشعارات دلوقتي")
        val out = JSONArray()
        for (sbn in active.take(limit(args, 30, 100))) {
            val extras = sbn.notification.extras
            out.put(
                JSONObject()
                    .put("package", sbn.packageName)
                    .put("title", extras.getCharSequence(android.app.Notification.EXTRA_TITLE)?.toString() ?: "")
                    .put("text", (extras.getCharSequence(android.app.Notification.EXTRA_BIG_TEXT)
                        ?: extras.getCharSequence(android.app.Notification.EXTRA_TEXT))?.toString() ?: "")
                    .put("time_ms", sbn.postTime),
            )
        }
        return JSONObject().put("notifications", out)
    }

    fun notificationsPost(context: Context, args: JSONObject): JSONObject {
        val title = args.optString("title").trim().ifEmpty { "وانيس" }
        val text = args.optString("text").trim()
        if (text.isEmpty()) fail("محتاج نص للإشعار")
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) {
            fail("الإشعارات مقفولة لوانيس على الموبايل")
        }
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = "wanees_brain"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && nm.getNotificationChannel(channel) == null) {
            nm.createNotificationChannel(
                NotificationChannel(channel, context.getString(R.string.nm_brain_channel), NotificationManager.IMPORTANCE_DEFAULT),
            )
        }
        val open = context.packageManager.getLaunchIntentForPackage(context.packageName)?.let {
            android.app.PendingIntent.getActivity(context, 0, it, android.app.PendingIntent.FLAG_UPDATE_CURRENT or android.app.PendingIntent.FLAG_IMMUTABLE)
        }
        val n = NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.drawable.ic_stat_nanomuse)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setAutoCancel(true)
            .apply { if (open != null) setContentIntent(open) }
            .build()
        return try {
            nm.notify((System.currentTimeMillis() % 100_000).toInt() + 50_000, n)
            JSONObject().put("shown", true)
        } catch (e: SecurityException) {
            fail("الإشعارات مقفولة لوانيس على الموبايل")
        }
    }

    // ── SMS and calls ────────────────────────────────────────────────────

    fun smsList(context: Context, args: JSONObject): JSONObject {
        val box = args.optString("box", "inbox").lowercase()
        val uri = when (box) {
            "sent" -> Telephony.Sms.Sent.CONTENT_URI
            "all" -> Telephony.Sms.CONTENT_URI
            else -> Telephony.Sms.Inbox.CONTENT_URI
        }
        val proj = arrayOf(Telephony.Sms.ADDRESS, Telephony.Sms.BODY, Telephony.Sms.DATE, Telephony.Sms.READ)
        val out = JSONArray()
        context.contentResolver.query(uri, proj, null, null, Telephony.Sms.DATE + " DESC")
            ?.use { c ->
                while (c.moveToNext() && out.length() < limit(args, 20, 100)) {
                    out.put(
                        JSONObject()
                            .put("address", c.getString(0) ?: "")
                            .put("body", c.getString(1) ?: "")
                            .put("date_ms", c.getLong(2))
                            .put("read", c.getInt(3) == 1),
                    )
                }
            } ?: fail("مش قادر أوصل للرسايل دلوقتي")
        return JSONObject().put("messages", out)
    }

    fun smsSend(context: Context, args: JSONObject): JSONObject {
        val to = args.optString("to").trim()
        val text = args.optString("text").trim()
        if (to.isEmpty() || text.isEmpty()) fail("محتاج رقم ونص الرسالة")
        val sm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            context.getSystemService(SmsManager::class.java)
        } else {
            @Suppress("DEPRECATION") SmsManager.getDefault()
        } ?: fail("خدمة الرسايل مش متاحة على الموبايل")
        val parts = sm.divideMessage(text)
        val latch = CountDownLatch(parts.size)
        var failures = 0
        val action = "io.github.wanees.SMS_SENT"
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(ctx: Context?, intent: Intent?) {
                if (resultCode != android.app.Activity.RESULT_OK) failures++
                latch.countDown()
            }
        }
        ContextCompat.registerReceiver(context, receiver, IntentFilter(action), ContextCompat.RECEIVER_NOT_EXPORTED)
        return try {
            val sentIntents = parts.map {
                android.app.PendingIntent.getBroadcast(
                    context, it.hashCode(), Intent(action),
                    android.app.PendingIntent.FLAG_ONE_SHOT or android.app.PendingIntent.FLAG_IMMUTABLE,
                )
            }
            sm.sendMultipartTextMessage(to, null, parts, ArrayList(sentIntents), null)
            val confirmed = latch.await(10, TimeUnit.SECONDS)
            if (confirmed && failures > 0) fail("الرسالة ما اتبعتتش، اتأكد من الرقم والشبكة")
            JSONObject().put("sent", true).put("confirmed", confirmed).put("parts", parts.size).put("to", to)
        } catch (e: WaneesToolException) {
            throw e
        } catch (e: Exception) {
            fail("مش قادر أبعت الرسالة دلوقتي")
        } finally {
            runCatching { context.unregisterReceiver(receiver) }
        }
    }

    fun callsLog(context: Context, args: JSONObject): JSONObject {
        val proj = arrayOf(
            CallLog.Calls.NUMBER, CallLog.Calls.TYPE, CallLog.Calls.DATE,
            CallLog.Calls.DURATION, CallLog.Calls.CACHED_NAME,
        )
        val out = JSONArray()
        context.contentResolver.query(CallLog.Calls.CONTENT_URI, proj, null, null, CallLog.Calls.DATE + " DESC")
            ?.use { c ->
                while (c.moveToNext() && out.length() < limit(args, 20, 100)) {
                    val type = c.getInt(1)
                    out.put(
                        JSONObject()
                            .put("number", c.getString(0) ?: "")
                            .put("name", c.getString(4) ?: "")
                            .put("type", when (type) {
                                CallLog.Calls.INCOMING_TYPE -> "incoming"
                                CallLog.Calls.OUTGOING_TYPE -> "outgoing"
                                CallLog.Calls.MISSED_TYPE -> "missed"
                                else -> "other"
                            })
                            .put("date_ms", c.getLong(2))
                            .put("duration_s", c.getLong(3)),
                    )
                }
            } ?: fail("مش قادر أوصل لسجل المكالمات دلوقتي")
        return JSONObject().put("calls", out)
    }

    fun callsDial(context: Context, args: JSONObject): JSONObject {
        val number = args.optString("number").trim()
        if (number.isEmpty()) fail("محتاج رقم التليفون")
        val intent = Intent(Intent.ACTION_CALL, Uri.parse("tel:$number")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            context.startActivity(intent)
            JSONObject().put("calling", number)
        } catch (e: Exception) {
            fail("مش قادر أبدأ المكالمة دلوقتي")
        }
    }

    // ── media, apps, device ──────────────────────────────────────────────

    fun mediaList(context: Context, args: JSONObject): JSONObject {
        val type = args.optString("type", "images").lowercase()
        val (uri, perm) = when (type) {
            "videos" -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI to Manifest.permission.READ_MEDIA_VIDEO
            "audio" -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI to Manifest.permission.READ_MEDIA_AUDIO
            else -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI to Manifest.permission.READ_MEDIA_IMAGES
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, perm) != PackageManager.PERMISSION_GRANTED
        ) {
            fail("إذن الوصول للوسائط مش مفعّل")
        }
        val proj = arrayOf(
            MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME,
            MediaStore.MediaColumns.SIZE, MediaStore.MediaColumns.DATE_ADDED, MediaStore.MediaColumns.MIME_TYPE,
        )
        val out = JSONArray()
        context.contentResolver.query(uri, proj, null, null, MediaStore.MediaColumns.DATE_ADDED + " DESC")
            ?.use { c ->
                while (c.moveToNext() && out.length() < limit(args, 50, 200)) {
                    val id = c.getLong(0)
                    out.put(
                        JSONObject()
                            .put("id", id)
                            .put("name", c.getString(1) ?: "")
                            .put("size_bytes", c.getLong(2))
                            .put("date_ms", c.getLong(3) * 1000)
                            .put("mime", c.getString(4) ?: "")
                            .put("uri", Uri.withAppendedPath(uri, id.toString()).toString()),
                    )
                }
            } ?: fail("مش قادر أوصل للوسائط دلوقتي")
        return JSONObject().put("items", out)
    }

    fun appsList(context: Context, args: JSONObject): JSONObject {
        val out = JSONArray()
        for (app in HandsApps.launchable(context).take(300)) {
            out.put(JSONObject().put("name", app.label).put("package", app.packageName))
        }
        return JSONObject().put("apps", out)
    }

    fun appsLaunch(context: Context, args: JSONObject): JSONObject {
        val name = args.optString("name").trim()
        if (name.isEmpty()) fail("محتاج اسم التطبيق")
        val app = HandsApps.resolve(context, name) ?: fail("مش لاقي تطبيق بالاسم ده على الموبايل")
        if (!HandsApps.open(context, app)) fail("مش قادر أفتح التطبيق دلوقتي")
        return JSONObject().put("opened", app.label).put("package", app.packageName)
    }

    fun deviceInfo(context: Context, args: JSONObject): JSONObject {
        val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val level = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val charging = bm.isCharging
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as android.net.ConnectivityManager
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        val network = when {
            caps == null -> "offline"
            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR) -> "cellular"
            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
            else -> "other"
        }
        val stat = StatFs(android.os.Environment.getDataDirectory().path)
        return JSONObject()
            .put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
            .put("android", Build.VERSION.RELEASE)
            .put("battery_percent", level)
            .put("charging", charging)
            .put("network", network)
            .put("storage_free_bytes", stat.availableBytes)
            .put("app_version", com.openminis.app.BuildConfig.VERSION_NAME)
    }

    fun clipboardGet(context: Context, args: JSONObject): JSONObject {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = cm.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(context)?.toString()
        if (text.isNullOrEmpty()) fail("الحافظة فاضية أو مش متاحة دلوقتي")
        return JSONObject().put("text", text.take(100_000))
    }

    fun clipboardSet(context: Context, args: JSONObject): JSONObject {
        val text = args.optString("text")
        if (text.isEmpty()) fail("محتاج نص للحافظة")
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("wanees", text))
        return JSONObject().put("set", true)
    }

    fun usageStats(context: Context, args: JSONObject): JSONObject {
        val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), context.packageName)
        } else {
            @Suppress("DEPRECATION") appOps.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), context.packageName)
        }
        if (mode != AppOpsManager.MODE_ALLOWED) fail("إذن إحصائيات الاستخدام مش مفعّل، فعّله من الإعدادات")
        val usm = context.getSystemService(Context.USAGE_STATS_SERVICE) as android.app.usage.UsageStatsManager
        val end = System.currentTimeMillis()
        val stats = usm.queryUsageStats(android.app.usage.UsageStatsManager.INTERVAL_DAILY, end - 24 * 60 * 60 * 1000L, end)
        val out = JSONArray()
        stats.filter { it.totalTimeInForeground > 0 }
            .sortedByDescending { it.totalTimeInForeground }
            .take(10)
            .forEach {
                out.put(
                    JSONObject().put("package", it.packageName)
                        .put("minutes", it.totalTimeInForeground / 60_000),
                )
            }
        return JSONObject().put("apps", out)
    }

    // ── small device actions ─────────────────────────────────────────────

    fun flashlightSet(context: Context, args: JSONObject): JSONObject {
        val on = args.optBoolean("on", true)
        val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val id = cm.cameraIdList.firstOrNull { camId ->
            cm.getCameraCharacteristics(camId).get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
        } ?: fail("الموبايل ده مفيهوش فلاش")
        return try {
            cm.setTorchMode(id, on)
            JSONObject().put("on", on)
        } catch (e: Exception) {
            fail("مش قادر أشغّل الفلاش دلوقتي")
        }
    }

    fun vibrate(context: Context, args: JSONObject): JSONObject {
        val ms = args.optLong("duration_ms", 300).coerceIn(10, 5000)
        val vibrator: Vibrator? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            (context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
        } else {
            @Suppress("DEPRECATION") context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
        }
        if (vibrator?.hasVibrator() != true) fail("الموبايل ده مفيهوش اهتزاز")
        vibrator.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE))
        return JSONObject().put("vibrated_ms", ms)
    }

    fun screenWake(context: Context, args: JSONObject): JSONObject {
        val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        @Suppress("DEPRECATION")
        val lock = pm.newWakeLock(
            PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP or PowerManager.ON_AFTER_RELEASE,
            "wanees:brain",
        )
        lock.acquire(3000)
        return JSONObject().put("woke", true)
    }

    fun screenCapture(context: Context, args: JSONObject): JSONObject {
        val svc = MinisAccessibilityService.getInstance() ?: fail("خدمة التحكم في الشاشة مش مفعّلة، فعّلها من الإعدادات")
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) fail("تصوير الشاشة محتاج أندرويد 11 أو أحدث")
        val shot = svc.captureScreenshot(timeoutMs = 6_000)
        val bmp = shot.bitmap ?: fail("تصوير الشاشة فشل دلوقتي")
        val scaled = if (bmp.width > 1080) Bitmap.createScaledBitmap(bmp, 1080, (bmp.height * 1080f / bmp.width).toInt().coerceAtLeast(1), true) else bmp
        val out = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, 80, out)
        if (scaled !== bmp) scaled.recycle()
        val bytes = out.toByteArray()
        return JSONObject().put("mime", "image/jpeg").put("bytes", bytes.size)
            .put("data", Base64.encodeToString(bytes, Base64.NO_WRAP))
    }

    private val tts: TextToSpeechManager by lazy { TextToSpeechManager() }
    @Volatile private var ttsReady = false

    fun ttsSpeak(context: Context, args: JSONObject): JSONObject {
        val text = args.optString("text").trim()
        if (text.isEmpty()) fail("محتاج نص أقوله")
        if (!ttsReady) {
            tts.init(context.applicationContext)
            ttsReady = true
        }
        tts.speak(text.take(1000))
        return JSONObject().put("spoken", true)
    }

    // ── camera ───────────────────────────────────────────────────────────

    fun cameraCapture(context: Context, args: JSONObject): JSONObject {
        val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val cameraId = cm.cameraIdList.firstOrNull { id ->
            cm.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
        } ?: cm.cameraIdList.firstOrNull() ?: fail("مفيش كاميرا على الموبايل")
        val thread = HandlerThread("wanees-camera").apply { start() }
        val handler = Handler(thread.looper)
        val reader = ImageReader.newInstance(1920, 1440, ImageFormat.JPEG, 1)
        val latch = CountDownLatch(1)
        var jpeg: ByteArray? = null
        var error: String? = null
        reader.setOnImageAvailableListener({ r ->
            val image = r.acquireLatestImage()
            if (image != null) {
                val buffer = image.planes[0].buffer
                jpeg = ByteArray(buffer.remaining()).also { buffer.get(it) }
                image.close()
            }
            latch.countDown()
        }, handler)
        var device: CameraDevice? = null
        try {
            val openLatch = CountDownLatch(1)
            cm.openCamera(cameraId, object : CameraDevice.StateCallback() {
                override fun onOpened(camera: CameraDevice) { device = camera; openLatch.countDown() }
                override fun onDisconnected(camera: CameraDevice) { camera.close(); error = "disconnected"; openLatch.countDown() }
                override fun onError(camera: CameraDevice, code: Int) { camera.close(); error = "camera error $code"; openLatch.countDown() }
            }, handler)
            if (!openLatch.await(8, TimeUnit.SECONDS) || device == null) fail("مش قادر أفتح الكاميرا دلوقتي")
            val sessionLatch = CountDownLatch(1)
            var session: CameraCaptureSession? = null
            device!!.createCaptureSession(listOf(reader.surface), object : CameraCaptureSession.StateCallback() {
                override fun onConfigured(s: CameraCaptureSession) { session = s; sessionLatch.countDown() }
                override fun onConfigureFailed(s: CameraCaptureSession) { error = "configure failed"; sessionLatch.countDown() }
            }, handler)
            if (!sessionLatch.await(8, TimeUnit.SECONDS) || session == null) fail("مش قادر أجهز الكاميرا دلوقتي")
            val request = device!!.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                addTarget(reader.surface)
            }.build()
            session!!.capture(request, null, handler)
            if (!latch.await(10, TimeUnit.SECONDS) || jpeg == null) fail("تصوير الصورة فشل دلوقتي")
        } catch (e: WaneesToolException) {
            throw e
        } catch (e: SecurityException) {
            fail("إذن الكاميرا مش مفعّل")
        } catch (e: Exception) {
            fail("مش قادر أصوّر دلوقتي")
        } finally {
            runCatching { device?.close() }
            runCatching { reader.close() }
            thread.quitSafely()
        }
        val bytes = jpeg ?: fail("تصوير الصورة فشل دلوقتي")
        val name = "wanees-${System.currentTimeMillis()}.jpg"
        val uri = savePhoto(context, name, bytes)
        val small = downscaleJpeg(bytes, 1024)
        return JSONObject()
            .put("uri", uri?.toString() ?: "")
            .put("name", name)
            .put("mime", "image/jpeg")
            .put("bytes", bytes.size)
            .put("data", Base64.encodeToString(small, Base64.NO_WRAP))
    }

    private fun savePhoto(context: Context, name: String, bytes: ByteArray): Uri? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, name)
                put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Wanees")
            }
            val uri = context.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
            uri?.also { u -> context.contentResolver.openOutputStream(u)?.use { it.write(bytes) } }
        } else {
            val dir = File(context.getExternalFilesDir(android.os.Environment.DIRECTORY_PICTURES), "Wanees").apply { mkdirs() }
            val f = File(dir, name)
            f.writeBytes(bytes)
            Uri.fromFile(f)
        }
    }

    private fun downscaleJpeg(bytes: ByteArray, maxWidth: Int): ByteArray {
        val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return bytes
        if (bmp.width <= maxWidth) return bytes
        val scaled = Bitmap.createScaledBitmap(bmp, maxWidth, (bmp.height * maxWidth.toFloat() / bmp.width).toInt().coerceAtLeast(1), true)
        val out = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, 70, out)
        scaled.recycle()
        bmp.recycle()
        return out.toByteArray()
    }

    // ── opening things ───────────────────────────────────────────────────

    fun openUrl(context: Context, args: JSONObject): JSONObject {
        val url = args.optString("url").trim()
        if (url.isEmpty()) fail("محتاج رابط")
        val uri = Uri.parse(url)
        val intent = if (OwnScheme.isOwn(uri.scheme)) {
            OwnScheme.intent(context, uri)
        } else {
            Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return try {
            context.startActivity(intent)
            JSONObject().put("opened", url)
        } catch (e: Exception) {
            fail("مفيش تطبيق على الموبايل يفتح الرابط ده")
        }
    }

    fun screenOpen(context: Context, args: JSONObject): JSONObject {
        val id = args.optString("screen_id").trim()
        val screen = WaneesScreens.screen(id) ?: fail("مش عارف الشاشة دي")
        context.startActivity(OwnScheme.intent(context, Uri.parse(screen.deepLink), Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP))
        return JSONObject().put("opened", screen.id).put("name_ar", screen.nameAr)
    }

    fun chatAction(context: Context, args: JSONObject, action: String): JSONObject {
        context.startActivity(OwnScheme.intent(context, Uri.parse("minis://action/$action"), Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP))
        return JSONObject().put("opened", action)
    }

    // ── app files ────────────────────────────────────────────────────────

    private fun filesRoot(context: Context): File =
        (context.getExternalFilesDir(null) ?: context.filesDir).canonicalFile

    private fun confined(context: Context, path: String): File {
        val root = filesRoot(context)
        val f = File(root, path.trim().trimStart('/')).canonicalFile
        if (f.path != root.path && !f.path.startsWith(root.path + File.separator)) {
            fail("المسار ده بره ملفات وانيس")
        }
        return f
    }

    fun filesList(context: Context, args: JSONObject): JSONObject {
        val dir = confined(context, args.optString("path"))
        if (!dir.exists()) fail("المسار ده مش موجود")
        val out = JSONArray()
        val entries = if (dir.isFile) listOf(dir) else dir.listFiles()?.sortedWith(compareBy({ !it.isDirectory }, { it.name.lowercase() })).orEmpty()
        for (f in entries.take(200)) {
            out.put(
                JSONObject().put("name", f.name).put("type", if (f.isDirectory) "dir" else "file")
                    .put("size_bytes", f.length()).put("mtime_ms", f.lastModified()),
            )
        }
        return JSONObject().put("path", args.optString("path")).put("entries", out)
    }

    fun filesRead(context: Context, args: JSONObject): JSONObject {
        val f = confined(context, args.optString("path"))
        if (!f.isFile) fail("الملف ده مش موجود")
        if (f.length() > 256 * 1024) fail("الملف كبير، أقدر أقرأ لحد 256 كيلوبايت")
        return JSONObject().put("path", args.optString("path")).put("text", f.readText(Charsets.UTF_8)).put("bytes", f.length())
    }

    fun filesWrite(context: Context, args: JSONObject): JSONObject {
        val path = args.optString("path").trim()
        if (path.isEmpty()) fail("محتاج مسار للملف")
        val f = confined(context, path)
        if (f.isDirectory) fail("المسار ده مجلد مش ملف")
        f.parentFile?.mkdirs()
        val text = args.optString("text")
        f.writeText(text, Charsets.UTF_8)
        return JSONObject().put("path", path).put("bytes", text.toByteArray(Charsets.UTF_8).size)
    }
}
