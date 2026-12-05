import QtQuick
import qs.Common
import qs.Widgets
import qs.Modules.Plugins

PluginSettings {
    id: root
    pluginId: "qweather"

    StyledText {
        width: parent.width
        text: "和风天气"
        font.pixelSize: Theme.fontSizeLarge
        font.weight: Font.Medium
        color: Theme.surfaceText
    }

    StyledText {
        width: parent.width
        text: "在 dev.qweather.com 创建项目和凭据。API Host 是账号专属地址，在控制台“设置”里查看；API Key 在“项目管理”里创建。"
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }

    StringSetting {
        settingKey: "apiHost"
        label: "API Host"
        description: "账号专属 API Host，例如 abcd1234.qweatherapi.com，必填"
        placeholder: "abcd1234.qweatherapi.com"
        defaultValue: ""
    }

    StringSetting {
        settingKey: "apiKey"
        label: "API Key"
        description: "项目凭据中的 API KEY，必填"
        placeholder: "请输入 API Key"
        defaultValue: ""
    }

    SliderSetting {
        settingKey: "forecastDays"
        label: "逐日预报天数"
        description: "和风免费订阅支持 3–7 天；付费可到 10 天"
        defaultValue: 7
        minimum: 1
        maximum: 10
        unit: "天"
    }

    StyledText {
        width: parent.width
        text: "填写后离开输入框即保存。天气会在下一次刷新时使用新凭据（默认 15 分钟一次）。"
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }
}
