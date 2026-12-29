# Duper para Android

Este repositorio contiene la configuración de compilación de Duper y fija el código Android base como submódulo en una revisión concreta. Los cambios propios de Duper se aplican automáticamente durante la compilación.

## Clonar el proyecto

```bash
git clone --recurse-submodules https://github.com/luisangex3/Voxel---Survival09.git
```

Si ya clonaste el proyecto sin los submódulos:

```bash
git submodule update --init --recursive
```

## Compilar y probar Android

En GitHub abre **Actions → Build Duper Android APK** y revisa la ejecución más reciente. Cuando la compilación termina correctamente, el workflow publica el artefacto:

- `Duper-Debug-Universal-For-CI`: APK universal de depuración para pruebas internas.

**Ese APK no es una versión pública de distribución.** Usa el identificador de paquete heredado de Stoat y la firma de depuración de CI. No lo subas a MediaFire como lanzamiento público ni lo uses como base para actualizaciones de una versión release.

## Preparar una versión pública

Los APK ARM optimizados y el App Bundle firmado solo se generan cuando la identidad y firma de Duper están configuradas. Consulta [RELEASE_CONFIGURATION.md](RELEASE_CONFIGURATION.md) para conocer los requisitos exactos:

- identificador Android propio de Duper;
- aplicación Android de Firebase registrada con ese mismo identificador;
- cliente OAuth web de Google;
- keystore privado de release y sus secretos de GitHub Actions.

La configuración Firebase que está en el repositorio no sustituye el registro de producción de Duper. No introduzcas contraseñas, claves privadas ni secretos de servicio en archivos públicos.

## Windows

La acción **Build Duper for Windows** compila y empaqueta la aplicación de escritorio para Windows cuando el workflow termina correctamente.

## Licencia y código fuente

El cliente se basa en Stoat para Android y está sujeto a AGPL-3.0. Se conserva el aviso de terceros en [NOTICE.md](NOTICE.md) y la licencia en [LICENSE](LICENSE). Al distribuir una versión modificada, conserva los avisos aplicables y proporciona acceso al código fuente correspondiente y a los scripts necesarios para reconstruirla.
