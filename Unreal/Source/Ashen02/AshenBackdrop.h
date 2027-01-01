#pragma once

#include "CoreMinimal.h"

class ACameraActor;

namespace Ashen {

// Sent once each time the main menu takes the picture (AshenMenu.h). The host
// stops ticking the game's own effects there, so each of them clears itself.
inline TMulticastDelegate<void(ACameraActor*)>& BackdropBegan(){
 static TMulticastDelegate<void(ACameraActor*)> Event;
 return Event;
}

} // namespace Ashen
