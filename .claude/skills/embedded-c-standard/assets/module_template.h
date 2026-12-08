/**
 * @file    led_ctrl.h
 * @brief   Status-LED-Steuerung (Schicht: app) – Vorlage für öffentliche Modul-Header.
 *
 * Ersetze "led_ctrl"/"LED_CTRL" durch den Modulnamen. Nur das, was andere Module brauchen,
 * gehört in diesen Header. Interna bleiben in der .c-Datei.
 */
#ifndef APP_LED_CTRL_H
#define APP_LED_CTRL_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Statuscodes des Moduls. LED_CTRL_OK ist immer 0. */
typedef enum
{
    LED_CTRL_OK = 0,
    LED_CTRL_ERR_PARAM,      /**< ungültiger Parameter */
    LED_CTRL_ERR_STATE,      /**< Aufruf im falschen Zustand (z. B. vor init) */
    LED_CTRL_ERR_HAL         /**< Fehler aus der HAL weitergereicht */
} led_ctrl_status_t;

/** Betriebsart der LED. */
typedef enum
{
    LED_CTRL_MODE_OFF = 0,
    LED_CTRL_MODE_ON,
    LED_CTRL_MODE_BLINK
} led_ctrl_mode_t;

/** Konfiguration, wird beim init übergeben und kopiert. */
typedef struct
{
    uint16_t half_period_ms;  /**< halbe Blinkperiode in ms, gültig 10..5000 */
} led_ctrl_config_t;

/**
 * @brief  Initialisiert das Modul; LED ist danach aus (sicherer Zustand).
 * @param  cfg  Konfiguration, darf nicht NULL sein.
 * @return LED_CTRL_OK oder LED_CTRL_ERR_PARAM / LED_CTRL_ERR_HAL.
 * @req    SWE-001
 */
led_ctrl_status_t led_ctrl_init(const led_ctrl_config_t *cfg);

/**
 * @brief  Setzt die Betriebsart.
 * @param  mode  gewünschte Betriebsart.
 * @return LED_CTRL_OK, LED_CTRL_ERR_PARAM oder LED_CTRL_ERR_STATE.
 * @req    SWE-001
 */
led_ctrl_status_t led_ctrl_set_mode(led_ctrl_mode_t mode);

/**
 * @brief  Zyklischer Aufruf aus der Hauptschleife, einmal pro 1-ms-Tick.
 * @pre    led_ctrl_init() war erfolgreich.
 * @return LED_CTRL_OK oder LED_CTRL_ERR_HAL.
 * @req    SWE-001
 */
led_ctrl_status_t led_ctrl_on_tick_1ms(void);

#ifdef __cplusplus
}
#endif

#endif /* APP_LED_CTRL_H */
