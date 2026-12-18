package com.rafaga.share.installer

import android.app.BroadcastReceiver
import android.content.BroadcastReceiver as AndroidBroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.widget.Toast
import java.io.File

class ApkInstallStatusReceiver : AndroidBroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(
            PackageInstaller.EXTRA_STATUS,
            PackageInstaller.STATUS_FAILURE
        )
        val packageName = intent.getStringExtra(EXTRA_PACKAGE_NAME).orEmpty()

        when (status) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirmation = if (Build.VERSION.SDK_INT >= 33) {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                } else {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT)
                }
                confirmation?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (confirmation != null) context.startActivity(confirmation)
            }

            PackageInstaller.STATUS_SUCCESS -> {
                cleanup(intent)
                Toast.makeText(context, "Instalación completada: " + packageName, Toast.LENGTH_LONG).show()
            }

            else -> {
                cleanup(intent)
                val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)
                    ?: "Android rechazó la instalación."
                Toast.makeText(context, "No se pudo instalar: " + message, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun cleanup(intent: Intent) {
        val directory = intent.getStringExtra(EXTRA_STAGING_DIR)?.let(::File) ?: return
        directory.listFiles()?.forEach { it.delete() }
        directory.delete()
    }

    companion object {
        const val ACTION_INSTALL_STATUS = "com.rafaga.share.INSTALL_STATUS"
        const val EXTRA_STAGING_DIR = "staging_dir"
        const val EXTRA_PACKAGE_NAME = "package_name"
    }
}
