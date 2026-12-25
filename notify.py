"""Notifications de macOS. Ne marche que dans l'app construite, pas depuis les sources."""
import objc
from Foundation import NSObject
from UserNotifications import (UNAuthorizationOptionAlert, UNAuthorizationOptionSound,
                               UNMutableNotificationContent,
                               UNNotificationPresentationOptionBanner,
                               UNNotificationPresentationOptionSound, UNNotificationRequest,
                               UNNotificationSound, UNUserNotificationCenter)


class Delegate(NSObject, protocols=[objc.protocolNamed("UNUserNotificationCenterDelegate")]):
    def userNotificationCenter_willPresentNotification_withCompletionHandler_(self, _, __, show):
        # Sans cela, rien ne s'affiche quand SCUF est au premier plan.
        show(UNNotificationPresentationOptionBanner | UNNotificationPresentationOptionSound)


delegate = Delegate.alloc().init()  # le centre ne le retient pas


def setup():
    """Demande l'autorisation ; macOS ne pose la question que la premiere fois."""
    center = UNUserNotificationCenter.currentNotificationCenter()
    center.setDelegate_(delegate)
    center.requestAuthorizationWithOptions_completionHandler_(
        UNAuthorizationOptionAlert | UNAuthorizationOptionSound, lambda granted, error: None)
    return True


def send(title, body):
    content = UNMutableNotificationContent.alloc().init()
    content.setTitle_(title)
    content.setBody_(body)
    content.setSound_(UNNotificationSound.defaultSound())
    # Meme identifiant : une nouvelle alerte remplace l'ancienne.
    request = UNNotificationRequest.requestWithIdentifier_content_trigger_(title, content, None)
    UNUserNotificationCenter.currentNotificationCenter(
        ).addNotificationRequest_withCompletionHandler_(request, None)
