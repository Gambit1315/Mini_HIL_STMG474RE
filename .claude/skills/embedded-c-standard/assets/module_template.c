/**
 * @file    led_ctrl.c
 * @brief   Status-LED-Steuerung (Schicht: app) – Vorlage für Modulimplementierungen.
 */
#include "led_ctrl.h"   /* eigener Header zuerst */

#include <stddef.h>     /* C-Standardheader */

#include "hal_gpio.h"   /* tiefere Schicht: nur HAL-Schnittstelle, nie Vendor-Header */

/* ---------- Konstanten (mit Einheit und Herkunft) ---------- */
#define LED_CTRL_HALF_PERIOD_MIN_MS (10U)    /* SWE-001: untere Grenze */
#define LED_CTRL_HALF_PERIOD_MAX_MS (5000U)  /* SWE-001: obere Grenze */

/* ---------- Modulzustand (dateilokal) ---------- */
typedef struct
{
    bool            initialized;
    led_ctrl_mode_t mode;
    uint16_t        half_period_ms;
    uint16_t        elapsed_ms;
    bool            led_on;
} led_ctrl_ctx_t;

static led_ctrl_ctx_t s_ctx = {0};

/* ---------- lokale Funktionen ---------- */
static led_ctrl_status_t led_ctrl_apply_output(bool on)
{
    led_ctrl_status_t status = LED_CTRL_OK;

    if (hal_gpio_write(HAL_PIN_LED_STATUS, on) != HAL_GPIO_OK)
    {
        status = LED_CTRL_ERR_HAL;
    }
    else
    {
        s_ctx.led_on = on;
    }
    return status;
}

/* ---------- öffentliche Funktionen ---------- */
led_ctrl_status_t led_ctrl_init(const led_ctrl_config_t *cfg)
{
    led_ctrl_status_t status = LED_CTRL_ERR_PARAM;   /* ein Ausgang am Ende (MISRA 15.5, HIS RETURN <= 1) */

    s_ctx.initialized = false;
    if ((cfg != NULL) &&
        (cfg->half_period_ms >= LED_CTRL_HALF_PERIOD_MIN_MS) &&
        (cfg->half_period_ms <= LED_CTRL_HALF_PERIOD_MAX_MS))
    {
        s_ctx.half_period_ms = cfg->half_period_ms;
        s_ctx.elapsed_ms     = 0U;
        s_ctx.mode           = LED_CTRL_MODE_OFF;
        status               = led_ctrl_apply_output(false);   /* sicherer Zustand */
        s_ctx.initialized    = (status == LED_CTRL_OK);
    }
    return status;
}

led_ctrl_status_t led_ctrl_set_mode(led_ctrl_mode_t mode)
{
    led_ctrl_status_t status = LED_CTRL_OK;

    if (!s_ctx.initialized)
    {
        status = LED_CTRL_ERR_STATE;
    }
    else
    {
        switch (mode)
        {
            case LED_CTRL_MODE_OFF:
                status = led_ctrl_apply_output(false);
                break;
            case LED_CTRL_MODE_ON:
                status = led_ctrl_apply_output(true);
                break;
            case LED_CTRL_MODE_BLINK:
                s_ctx.elapsed_ms = 0U;
                break;
            default:
                status = LED_CTRL_ERR_PARAM;
                break;
        }
        if (status == LED_CTRL_OK)
        {
            s_ctx.mode = mode;
        }
    }
    return status;
}

led_ctrl_status_t led_ctrl_on_tick_1ms(void)
{
    led_ctrl_status_t status = LED_CTRL_OK;

    if (s_ctx.initialized && (s_ctx.mode == LED_CTRL_MODE_BLINK))
    {
        s_ctx.elapsed_ms++;
        if (s_ctx.elapsed_ms >= s_ctx.half_period_ms)
        {
            s_ctx.elapsed_ms = 0U;
            status = led_ctrl_apply_output(!s_ctx.led_on);
        }
    }
    return status;
}
