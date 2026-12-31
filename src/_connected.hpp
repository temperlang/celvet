#pragma once

#include <string>
#include <celvet/init.hpp>

namespace celvet {
namespace _connected {

// C++ has no JSON values for celFromJson yet: its JSON libraries aren't
// standard.
inline temper::core::Str jsonValuesMissingIn() {
    return temper::core::Str(std::string("C++"));
}

} // namespace _connected
} // namespace celvet
