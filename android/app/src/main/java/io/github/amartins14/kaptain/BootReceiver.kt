package io.github.amartins14.kaptain

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** After boot or an app update, bring Kaptain back if this tablet is signed in. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        if (!context.core.tokens.hasSession) return
        KaptainService.start(context)
        context.startActivity(Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
